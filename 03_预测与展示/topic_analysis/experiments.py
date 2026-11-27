from __future__ import annotations

import time
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score
from sklearn.preprocessing import normalize

from .analysis import aggregate_articles, analyze, report
from .common import digest, environment, read_json, read_jsonl, write_csv, write_json, write_jsonl
from .corpus import make_units
from .models import SemanticEncoder, clean, cluster_metrics, fit_clusters, lexical, topic_descriptions


def robustness(rows, units, features, labels, cfg, method):
    result = []
    doc_counts = Counter(u["doc_id"] for u in units)
    weights = np.array([1/doc_counts[u["doc_id"]] for u in units]) if cfg.get("document_balance", True) else None
    for seed in cfg["seeds"]:
        if seed == cfg["seed"]:
            continue
        new_labels, _ = fit_clusters(features, [u["model_text"] for u in units], cfg, method, seed,
                                     sample_weight=weights)
        keep = (labels >= 0) & (new_labels >= 0)
        result.append({"scenario": "random_seed", "seed": seed, "n_common_units": len(labels),
                       "ARI_including_noise": float(adjusted_rand_score(labels, new_labels)),
                       "ARI_both_assigned": float(adjusted_rand_score(labels[keep], new_labels[keep])) if keep.sum() > 2 else None,
                       "both_assigned_fraction": float(keep.mean())})
    if cfg["robustness_refits"]:
        by_id = {r["doc_id"]: r for r in rows}
        largest = Counter(r["source"] for r in rows).most_common(1)[0][0]
        first = {}
        for row in sorted(rows, key=lambda r: (r.get("available_date") or "9999", r["doc_id"])):
            first.setdefault(row["near_group"], row["doc_id"])
        for name, predicate in [
            ("remove_largest_source", lambda r: r["source"] != largest),
            ("one_report_per_near_group", lambda r: first[r["near_group"]] == r["doc_id"]),
        ]:
            keep = np.asarray([predicate(by_id[u["doc_id"]]) for u in units])
            if keep.sum() < max(12, cfg["selected_k"] + 1) or keep.all():
                result.append({"scenario": name, "status": "not_applicable", "n_common_units": int(keep.sum())})
                continue
            subset = [u["model_text"] for u, yes in zip(units, keep) if yes]
            # Semantic encoder is frozen; lexical SVD is refitted on the subset.
            transformed = features[keep]
            if all(u["kind"] == "document" for u in units) and method == "tfidf":
                transformed, _ = lexical(subset, cfg)
            new_labels, _ = fit_clusters(transformed, subset, cfg,
                                         "kmeans" if method == "tfidf" else method,
                                         sample_weight=weights[keep] if weights is not None else None)
            result.append({"scenario": name, "n_common_units": int(keep.sum()),
                           "ARI_including_noise": float(adjusted_rand_score(labels[keep], new_labels)),
                           "feature_scope": "refit_lexical" if method == "tfidf" else "frozen_semantic_encoder",
                           "removed_source": largest if name == "remove_largest_source" else None})
    return result


def run(cfg, baseline_only=False, allow_partial=False):
    out = Path(cfg["output"])
    rows = read_jsonl(out / "prepared/articles.jsonl")
    write_json(out / "audit/environment.json", environment())
    encoder = SemanticEncoder(cfg)
    statuses = []
    errors = []
    experiments = ["tfidf_document"] if baseline_only else cfg["experiments"]
    for name in experiments:
        folder = out / "experiments" / name
        folder.mkdir(parents=True, exist_ok=True)
        start = time.perf_counter()
        print(f"Starting {name}", flush=True)
        try:
            if cfg.get('resume_completed') and (folder/'metrics.json').exists() and (folder/'labels.npy').exists():
                ignored={'output','release','batch_size','cache_directory','resume_completed','encode_group_size'}
                previous=read_json(folder/'config.json')
                if {k:v for k,v in previous.items() if k not in ignored}=={k:v for k,v in cfg.items() if k not in ignored}:
                    statuses.append({'experiment':name,'status':'complete','message':'reused completed fit on identical frozen full-corpus inputs'})
                    write_json(out/'run_status.json',statuses)
                    continue
            kind = "segments" if name.endswith("segments") else "evidence" if name.endswith("evidence") else "document"
            units = make_units(rows, kind, cfg)
            if len(units) < 4:
                raise ValueError("Too few source units")
            for unit in units:
                unit["model_text"] = clean(unit["text"], cfg["mask_countries"] or "masked" in name)
            texts = [u["model_text"] for u in units]
            if name.startswith("tfidf"):
                features, info = lexical(texts, cfg)
            else:
                features, info = encoder.encode(texts)
            method = "bertopic" if name.endswith("bertopic") else "kmeans"
            doc_counts = Counter(u["doc_id"] for u in units)
            weights = np.array([1/doc_counts[u["doc_id"]] for u in units]) if cfg.get("document_balance", True) else None
            labels, model = fit_clusters(features, texts, cfg, method, sample_weight=weights)
            info["unit_weighting"] = "per_document_total_one" if method == "kmeans" and weights is not None else "unweighted"
            descriptions = topic_descriptions(units, features, labels, cfg)
            assignments = aggregate_articles(rows, units, labels)
            metrics = cluster_metrics(features, labels, cfg["seed"])
            metrics.update(articles=len(rows), assigned_articles=sum(bool(a["topics"]) for a in assignments),
                           elapsed_seconds=round(time.perf_counter()-start, 3))
            write_json(folder / "config.json", cfg)
            write_json(folder / "representation.json", info)
            write_json(folder / "metrics.json", metrics)
            write_json(folder / "topics.json", descriptions)
            write_jsonl(folder / "units.jsonl", [{**u, "topic": int(l)} for u, l in zip(units, labels)])
            write_jsonl(folder / "article_topics.jsonl", assignments)
            write_csv(folder / "article_topics.csv", assignments)
            np.save(folder / "features.npy", features, allow_pickle=False)
            np.save(folder / "labels.npy", labels, allow_pickle=False)
            if method == "kmeans":
                grid = []
                for k in cfg["k_values"]:
                    if not 2 <= k < len(units):
                        continue
                    test_labels, _ = fit_clusters(features, texts, cfg, "kmeans", k=k, sample_weight=weights)
                    grid.append({"k": k, **cluster_metrics(features, test_labels, cfg["seed"])})
                write_csv(folder / "k_diagnostics.csv", grid)
            # Seed refits use the same method as the main experiment.
            robust_cfg = dict(cfg)
            if name.startswith("tfidf"):
                seed_results = robustness(rows, units, features, labels, {**cfg, "robustness_refits": False}, "kmeans")
                composition_results = robustness(rows, units, features, labels, {**cfg, "seeds": []}, "tfidf")
                stable = seed_results + composition_results
            else:
                stable = robustness(rows, units, features, labels, robust_cfg, method)
            write_csv(folder / "stability.csv", stable)
            analyze(rows, units, labels, assignments, descriptions, cfg, folder)
            statuses.append({"experiment": name, "status": "complete", "message": "automatic analysis; human review pending"})
        except Exception as exc:
            import traceback
            message = f"{type(exc).__name__}: {exc}"
            statuses.append({"experiment": name, "status": "failed", "message": message[:500]})
            (folder / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            errors.append(message)
        write_json(out / "run_status.json", statuses)
    # Compare article-level partitions on identical IDs; this is method agreement, not accuracy.
    comparisons = []
    complete = [s["experiment"] for s in statuses if s["status"] == "complete"]
    for i, left in enumerate(complete):
        a = {r["doc_id"]: r for r in read_jsonl(out / "experiments" / left / "article_topics.jsonl")}
        for right in complete[i+1:]:
            b = {r["doc_id"]: r for r in read_jsonl(out / "experiments" / right / "article_topics.jsonl")}
            ids = sorted(a.keys() & b.keys())
            common = [d for d in ids if a[d]["primary_topic"] >= 0 and b[d]["primary_topic"] >= 0]
            comparisons.append({"left": left, "right": right, "common_articles": len(ids),
                "both_assigned": len(common),
                "primary_topic_ARI": float(adjusted_rand_score([a[d]["primary_topic"] for d in common],
                                                               [b[d]["primary_topic"] for d in common])) if len(common) > 2 else None,
                "boundary": "Partition agreement on both-assigned articles; not multi-label accuracy or ranking."})
    write_csv(out / "method_agreement.csv", comparisons)
    report(cfg)
    if errors and not allow_partial:
        raise RuntimeError("Experiments failed; inspect run_status.json: " + errors[0])
    return statuses


def online(cfg):
    """Frozen train-only semantic KMeans; novelty score is diagnostic, not calibrated."""
    out = Path(cfg["output"])
    rows = [r for r in read_jsonl(out / "prepared/articles.jsonl")
            if r.get("available_date") and r.get("temporal_eligible")]
    train = [r for r in rows if r["available_date"] <= cfg["online_train_end"]]
    train_events = {e for r in train for e in r["event_ids"]}
    train_near = {r["near_group"] for r in train}
    from .provenance import url_keys
    train_urls = {key for r in train for key in r.get('url_identity_keys', url_keys(r))}
    test, excluded = [], []
    for row in rows:
        if row["available_date"] <= cfg["online_train_end"]:
            continue
        if (train_events.intersection(row["event_ids"]) or row["near_group"] in train_near
                or train_urls.intersection(row.get('url_identity_keys', url_keys(row)))):
            excluded.append({"doc_id": row["doc_id"], "reason": "event_near_duplicate_or_url_crosses_boundary"})
        else:
            test.append(row)
    if len(train) < cfg["selected_k"] + 1 or not test:
        raise ValueError("Insufficient leakage-safe temporal train/test samples")
    encoder = SemanticEncoder(cfg)
    x, identity = encoder.encode([clean(r["text"], cfg["mask_countries"]) for r in train])
    y, _ = encoder.encode([clean(r["text"], cfg["mask_countries"]) for r in test])
    model = KMeans(n_clusters=cfg["selected_k"], n_init=10, random_state=cfg["seed"]).fit(x)
    centroids = normalize(model.cluster_centers_)
    # All calibration quantities come from training data; threshold needs later human validation.
    threshold = float(np.quantile((x @ centroids.T).max(axis=1), cfg["online_unknown_quantile"]))
    similarities = y @ centroids.T
    predictions = [{"doc_id": row["doc_id"], "available_date": row["available_date"],
                    "topic": int(np.argmax(scores)) if scores.max() >= threshold else -1,
                    "similarity": float(scores.max()), "unknown": bool(scores.max() < threshold),
                    "boundary": "unknown means distant from training centroids, not a verified new topic"}
                   for row, scores in zip(test, similarities)]
    folder = out / "online"
    write_jsonl(folder / "assignments.jsonl", predictions)
    write_jsonl(folder / "excluded_cross_boundary.jsonl", excluded)
    write_json(folder / "metadata.json", {"train_docs": [r["doc_id"] for r in train],
               "test_docs": [r["doc_id"] for r in test], "train_end": cfg["online_train_end"],
               "threshold": threshold, "representation": identity,
               "boundary": "Historical temporal diagnostic; pretrained model can know post-event facts. Not prospective validation or risk prediction."})
    np.save(folder / "centroids.npy", centroids, allow_pickle=False)
