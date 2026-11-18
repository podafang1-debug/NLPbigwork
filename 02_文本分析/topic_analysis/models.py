from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import normalize

from .common import digest, write_json
from .corpus import exact_chunks

COUNTRIES = re.compile(r"\b(?:united states(?: of america)?|united kingdom|south korea|north korea|"
                       r"people['’]s republic of china|china|chinese|america[n]?|u\.?s\.?a?\.?|"
                       r"japan(?:ese)?|korea[n]?|australia[n]?|canad(?:a|ian)|mexic(?:o|an)|"
                       r"russia[n]?|taiwan(?:ese)?|hong kong|beijing|washington)\b", re.I)


def clean(text, mask=False):
    # Offset-bearing source text remains untouched; cleaning is model-input only.
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"<[^>]{1,200}>", " ", text)
    if mask:
        text = COUNTRIES.sub("COUNTRY", text)
    return re.sub(r"\s+", " ", text).strip()


def lexical(texts, cfg):
    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2),
                                min_df=1 if len(texts) < 20 else 2,
                                max_df=1.0, sublinear_tf=True,
                                max_features=cfg["max_features"])
    matrix = vectorizer.fit_transform(texts)
    dimensions = min(cfg["svd_components"], matrix.shape[0] - 1, matrix.shape[1] - 1)
    if dimensions >= 2:
        svd = TruncatedSVD(n_components=dimensions, random_state=cfg["seed"])
        features = normalize(svd.fit_transform(matrix))
    else:
        features = normalize(matrix.toarray())
    return features, {"backend": "tfidf_svd", "features": matrix.shape[1],
                      "dimensions": features.shape[1], "fit_scope": "retrospective_selected_units"}


class SemanticEncoder:
    def __init__(self, cfg):
        self.cfg = cfg
        self.model = None
        self.cache = Path(cfg.get('cache_directory',Path(cfg["output"]).parent / ".topic_cache"))

    def load(self):
        if self.model is not None:
            return
        import torch
        from sentence_transformers import SentenceTransformer
        # Avoid pathological CPU oversubscription during small-batch embedding inference.
        torch.set_num_threads(min(8, torch.get_num_threads()))
        if self.cfg["local_files_only"]:
            root = Path(self.cfg["model"])
            if not root.is_dir():
                repository = self.cache / "models" / ("models--" + self.cfg["model"].replace("/", "--"))
                revision = self.cfg["model_revision"] or "main"
                ref = repository / "refs" / revision
                if ref.exists():
                    revision = ref.read_text().strip()
                root = repository / "snapshots" / revision
            weights = root / "model.safetensors"
            index = root / "model.safetensors.index.json"
            complete = weights.is_file()
            if index.is_file():
                import json
                shards = set(json.loads(index.read_text())["weight_map"].values())
                complete = bool(shards) and all((root / shard).is_file() for shard in shards)
            if not complete:
                raise FileNotFoundError("Qwen model weights are missing/incomplete. Run python -m topic_analysis download-model; partial downloads cannot be used for semantic results.")
        device = self.cfg["device"]
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        # A repository ID can trigger model-card metadata requests even with local_files_only.
        # Pass the verified snapshot directory to keep offline inference truly offline.
        model_location = str(root) if self.cfg["local_files_only"] else self.cfg["model"]
        self.model = SentenceTransformer(model_location, device=device,
                                        revision=self.cfg["model_revision"],
                                        cache_folder=str(self.cache / "models"),
                                        local_files_only=self.cfg["local_files_only"],
                                        trust_remote_code=False,
                                        **({'model_kwargs':{'torch_dtype':self.cfg['torch_dtype']}} if self.cfg.get('torch_dtype') and device=='cuda' else {}))
        self.model.max_seq_length = self.cfg["max_seq_length"]
        commit = getattr(self.model[0].auto_model.config, "_commit_hash", None)
        if not commit and self.cfg["local_files_only"] and root.parent.name == "snapshots":
            commit = root.name
        self.identity = {"model": self.cfg["model"], "revision": commit or self.cfg["model_revision"],
                         "max_seq_length": self.cfg["max_seq_length"], "pooling": "token_count_weighted_chunks",
                         "device": device, "prompt": "none_for_symmetric_clustering"}
        if self.cfg.get('torch_dtype') and device=='cuda':self.identity['torch_dtype']=self.cfg['torch_dtype']

    def token_chunks(self, text):
        # Use tokenizer length, not character count; never silently truncate long articles.
        budget = self.cfg["max_seq_length"] - 16
        if budget < 16:
            raise ValueError("max_seq_length must be at least 32")
        result = []
        for a, b in exact_chunks(text, 1800):
            tokens = self.model.tokenizer.encode(text[a:b], add_special_tokens=False)
            for offset in range(0, len(tokens), budget):
                chunk = tokens[offset:offset+budget]
                result.append((self.model.tokenizer.decode(chunk, skip_special_tokens=True), len(chunk)))
        return result or [(" ", 1)]

    def encode(self, texts):
        self.load()
        self.cache.mkdir(parents=True, exist_ok=True)
        results = [None] * len(texts)
        missing = []
        keys = []
        for i, text in enumerate(texts):
            key = digest([self.identity, text])
            keys.append(key)
            path = self.cache / (key + ".npy")
            if path.exists():
                results[i] = np.load(path, allow_pickle=False)
            else:
                missing.append(i)
        # Cache after every small group of units, so interrupted runs can resume.
        group_size=self.cfg.get('encode_group_size',12)
        for pos in range(0, len(missing), group_size):
            ids = missing[pos:pos+group_size]
            chunks, owners, weights = [], [], []
            for i in ids:
                for chunk, weight in self.token_chunks(texts[i]):
                    chunks.append(chunk)
                    owners.append(i)
                    weights.append(weight)
            while True:
                try:
                    embeddings = self.model.encode(chunks, batch_size=self.cfg["batch_size"],
                                                   normalize_embeddings=True, convert_to_numpy=True,
                                                   show_progress_bar=False)
                    break
                except RuntimeError as exc:
                    if 'out of memory' not in str(exc).lower() or self.cfg['batch_size']<=1:raise
                    self.cfg['batch_size']=max(1,self.cfg['batch_size']//2)
                    print(f"Retrying smaller GPU batch: {self.cfg['batch_size']}",flush=True)
            owners = np.asarray(owners)
            for i in ids:
                mask = owners == i
                vector = np.average(embeddings[mask], axis=0, weights=np.asarray(weights)[mask])
                vector = vector / max(np.linalg.norm(vector), 1e-12)
                results[i] = vector.astype("float32")
                path = self.cache / (keys[i] + ".npy")
                with path.with_suffix(".tmp").open("wb") as stream:
                    np.save(stream, results[i], allow_pickle=False)
                path.with_suffix(".tmp").replace(path)
            print(f"semantic units {min(pos+group_size,len(missing))}/{len(missing)} (cached {len(texts)-len(missing)})", flush=True)
        matrix = np.asarray(results, dtype="float32")
        if not np.isfinite(matrix).all() or matrix.ndim != 2:
            raise ValueError("Invalid embedding matrix")
        return matrix, {"backend": "sentence_transformers", **self.identity, "units": len(texts),
                        'effective_batch_size':self.cfg['batch_size']}


def fit_clusters(features, texts, cfg, method="kmeans", seed=None, k=None, sample_weight=None):
    seed = cfg["seed"] if seed is None else seed
    if method == "kmeans":
        k = min(k or cfg["selected_k"], len(features) - 1)
        if k < 2:
            raise ValueError("At least three units required")
        model = KMeans(n_clusters=k, random_state=seed, n_init=10)
        labels = model.fit_predict(features, sample_weight=sample_weight)
    elif method == "bertopic":
        from bertopic import BERTopic
        from umap import UMAP
        from hdbscan import HDBSCAN
        model = BERTopic(embedding_model=None,
                        umap_model=UMAP(n_neighbors=min(15, len(features)-1), n_components=5,
                                        metric="cosine", random_state=seed, init="random", n_jobs=1),
                        hdbscan_model=HDBSCAN(min_cluster_size=min(cfg["min_cluster_size"], max(2, len(features)//4)),
                                              prediction_data=True),
                        vectorizer_model=CountVectorizer(stop_words="english", ngram_range=(1, 2)),
                        calculate_probabilities=False, verbose=False)
        labels, _ = model.fit_transform(texts, features)
        labels = np.asarray(labels)
    else:
        raise ValueError(method)
    return labels, model


def cluster_metrics(features, labels, seed):
    valid = labels >= 0
    unique = sorted(set(labels[valid]))
    sizes = [int(np.sum(labels == label)) for label in unique]
    score = None
    if 1 < len(unique) < int(valid.sum()):
        try:
            score = float(silhouette_score(features[valid], labels[valid], metric="cosine",
                                           sample_size=min(1000, int(valid.sum())), random_state=seed))
        except ValueError:
            pass
    return {"n_units": len(labels), "topics": len(unique), "outlier_fraction": float(np.mean(~valid)),
            "min_cluster_size": min(sizes) if sizes else 0, "max_cluster_size": max(sizes) if sizes else 0,
            "silhouette_own_space": score,
            "boundary": "Silhouettes from different representations/granularities are not head-to-head quality scores."}


def topic_descriptions(units, features, labels, cfg):
    topics = sorted(set(int(x) for x in labels if x >= 0))
    if not topics:
        return []
    # Class-based TF-IDF: aggregate each topic before computing its term representation.
    topic_texts = [" ".join(u["model_text"] for u, label in zip(units, labels) if label == topic) for topic in topics]
    count = CountVectorizer(stop_words="english", ngram_range=(1, 2), max_features=cfg["max_features"])
    counts = count.fit_transform(topic_texts).astype(float)
    totals = np.asarray(counts.sum(axis=1)).ravel()
    word_totals = np.asarray(counts.sum(axis=0)).ravel()
    idf = np.log(1 + float(totals.mean()) / np.maximum(word_totals, 1))
    weights = counts.multiply(1 / np.maximum(totals, 1)[:, None]).multiply(idf).toarray()
    terms = count.get_feature_names_out()
    result = []
    for ti, topic in enumerate(topics):
        ids = np.flatnonzero(labels == topic)
        centroid = normalize(features[ids].mean(axis=0).reshape(1, -1))[0]
        relevance = features[ids] @ centroid
        candidates = sorted(range(len(ids)), key=lambda j: -relevance[j])
        chosen, seen_docs = [], set()
        while candidates and len(chosen) < cfg["representatives"]:
            # Prefer document diversity and penalize redundant chunks.
            best = max(candidates, key=lambda j: float(relevance[j]) - (.25 * max(
                (float(features[ids[j]] @ features[c]) for c in chosen), default=0))
                - (1 if units[ids[j]]["doc_id"] in seen_docs else 0))
            chosen.append(int(ids[best]))
            seen_docs.add(units[ids[best]]["doc_id"])
            candidates.remove(best)
        top = [str(terms[j]) for j in np.argsort(weights[ti])[::-1][:15]]
        reps = [{"unit_id": units[i]["unit_id"], "doc_id": units[i]["doc_id"],
                 "start": units[i]["start"], "end": units[i]["end"], "text": units[i]["text"],
                 "action_ids": units[i]["action_ids"]} for i in chosen]
        result.append({"topic": topic, "label": " / ".join(top[:3]), "label_source": "automatic_keywords",
                       "keywords": top, "n_units": len(ids), "n_articles": len({units[i]["doc_id"] for i in ids}),
                       "representatives": reps})
    return result
