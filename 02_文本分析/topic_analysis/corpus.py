from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors

from .common import digest, read_json, read_jsonl, write_csv, write_json, write_jsonl


def language(text):
    """Conservative script-based heuristic, not a trained language detector."""
    letters = re.findall(r"[^\W\d_]", text, re.UNICODE)
    if not letters:
        return "unknown"
    n = len(letters)
    if len(re.findall(r"[\u3040-\u30ff]", text)) / n > .03:
        return "ja"
    if len(re.findall(r"[\uac00-\ud7af]", text)) / n > .1:
        return "ko"
    if len(re.findall(r"[\u4e00-\u9fff]", text)) / n > .2:
        return "zh"
    if len(re.findall(r"[A-Za-z]", text)) / n > .8:
        # Distinguish English from other Latin-script languages conservatively.
        words = re.findall(r"[a-z]+", text.lower())
        hits = sum(w in {"the", "and", "of", "to", "in", "that", "with", "for", "is", "on"} for w in words)
        return "en" if hits / max(1, len(words)) > .06 else "latin_unknown"
    return "unknown"


def exact_chunks(text, max_chars):
    """Contiguous source spans; no normalization before offsets are recorded."""
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            candidates = [m.end() for m in re.finditer(r"\n|(?<=[.!?。！？])\s+", text[start:end])]
            valid = [x for x in candidates if x >= max_chars // 2]
            if valid:
                end = start + valid[-1]
        yield start, end
        start = end


def merged_windows(evidence, length, context):
    intervals = sorted((max(0, q["start"] - context), min(length, q["end"] + context)) for q in evidence)
    result = []
    for start, end in intervals:
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def grouped_sample(rows, limit, seed):
    """Deterministic round-robin across year/main-dyad/label strata."""
    if not limit or limit >= len(rows):
        return sorted(rows, key=lambda r: r["doc_id"])
    rng = np.random.default_rng(seed)
    groups = defaultdict(list)
    for row in rows:
        groups[(row["year"], tuple(row["dyads"][:1]), tuple(row["article_labels"]))].append(row)
    keys = sorted(groups, key=str)
    rng.shuffle(keys)
    for key in keys:
        groups[key].sort(key=lambda r: r["doc_id"])
        rng.shuffle(groups[key])
    result = []
    while len(result) < limit:
        for key in keys:
            if groups[key] and len(result) < limit:
                result.append(groups[key].pop())
    return sorted(result, key=lambda r: r["doc_id"])


def near_groups(rows, threshold):
    """Flag lexical near duplicates, never claim these are the same policy."""
    if len(rows) < 2:
        return {r["doc_id"]: r["doc_id"] for r in rows}, []
    vectors = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=30000).fit_transform(
        [r["text"] for r in rows])
    neighbors = NearestNeighbors(metric="cosine", algorithm="brute").fit(vectors)
    distances, indices = neighbors.radius_neighbors(vectors, radius=1-threshold)
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    pairs = []
    for i, (ds, js) in enumerate(zip(distances, indices)):
        for distance, j in zip(ds, js):
            if j > i:
                a, b = find(i), find(int(j))
                parent[max(a, b)] = min(a, b)
                pairs.append({"left": rows[i]["doc_id"], "right": rows[j]["doc_id"],
                              "cosine": round(float(1-distance), 6)})
    return {r["doc_id"]: rows[find(i)]["doc_id"] for i, r in enumerate(rows)}, pairs


def prepare(cfg):
    out = Path(cfg["output"])
    if (out / "effective_config.json").exists() and read_json(out / "effective_config.json") != cfg:
        raise ValueError("Output directory contains a different frozen config. Use a new --output to preserve review work.")
    release = Path(cfg["release"])
    required = ["articles.jsonl", "article_texts.jsonl", "policy_actions.jsonl", "policy_events.jsonl"]
    manifest = {r["path"]: r for r in read_json(release / "manifest.json")["files"]}
    hashes = {}
    for name in required:
        path = release / "data" / name
        if not path.exists():
            raise FileNotFoundError(f"Missing {path}; restore the release first")
        hashes[name] = digest(path.read_bytes())
        expected = manifest.get("data/" + name, {}).get("sha256")
        if expected != hashes[name]:
            raise ValueError(f"Frozen input checksum mismatch: {name}")
    articles = read_jsonl(release / "data/articles.jsonl")
    from .provenance import reconcile
    provenance = reconcile(release)
    if any(r['text_quality'] != 'full' or not r['upstream_language']
           or r['upstream_language_conflict'] for r in provenance.values()):
        raise ValueError('Upstream body/quality/language lineage unresolved; inspect upstream audit')
    write_jsonl(out / 'audit/upstream_lineage.jsonl', provenance.values())
    texts = {r["doc_id"]: r for r in read_jsonl(release / "data/article_texts.jsonl")}
    events = read_jsonl(release / "data/policy_events.jsonl")
    actions = read_jsonl(release / "data/policy_actions.jsonl")
    if len({r["doc_id"] for r in articles}) != len(articles):
        raise ValueError("Duplicate article IDs")
    by_doc = defaultdict(list)
    for action in actions:
        if action["doc_id"] not in texts:
            raise ValueError("Orphan action")
        by_doc[action["doc_id"]].append(action)
    all_rows, invalid_quotes = [], []
    for article in articles:
        doc = article["doc_id"]
        raw = texts[doc]["text"]
        display = texts[doc].get("display_text") or raw
        if len(raw) != len(display):
            raise ValueError(f"Display text changes offset length: {doc}")
        quotes = []
        dyads, tools, phases, scopes, event_ids = set(), set(), set(), set(), set()
        for record in by_doc[doc]:
            action = record["action"]
            for quote in action["evidence"]:
                start, end = quote["start"], quote["end"]
                if not (0 <= start < end <= len(raw)) or raw[start:end] != quote["quote"]:
                    invalid_quotes.append({"doc_id": doc, "action_id": record["action_id"]})
                else:
                    quotes.append({**quote, "action_id": record["action_id"]})
            if record.get("source_country") and record.get("target_country_code"):
                dyads.add(record["source_country"] + "->" + record["target_country_code"])
            tools.update(action.get("measure_types", []))
            phases.add(record["phase"])
            scopes.add(record["target_scope"])
            if record.get("event_id"):
                event_ids.add(record["event_id"])
        date = article.get("available_date")
        row = {**article, **provenance[doc], "text": display, "raw_text": raw,
               "language": provenance[doc]['upstream_language'],
               "language_heuristic": language(display),
               "language_method": "upstream_article.lang_exact_body_match",
               "source": urlparse(article["source_url"]).netloc.lower(),
               "year": date[:4] if date else "unknown", "dyads": sorted(dyads),
               "measure_types": sorted(tools), "phases": sorted(phases), "target_scopes": sorted(scopes),
               "event_ids": sorted(event_ids), "quotes": quotes,
               "has_actions": bool(by_doc[doc]), "body_hash": digest(raw.encode())}
        reasons = []
        if len(display.strip()) < 100:
            reasons.append("short_or_empty")
        if cfg["languages"] and row["language"] not in cfg["languages"]:
            reasons.append("language")
        if cfg["scope"] == "actions" and not row["has_actions"]:
            reasons.append("no_action")
        elif cfg["scope"] == "related" and not row["has_actions"] and not (
            {"threat_or_preparation", "uncertain", "relief_or_reversal", "new_policy_action"}
            & set(row["article_labels"])):
            reasons.append("unrelated_or_no_retained_signal")
        # Undated articles may still contribute to content analysis, never to time trends.
        if date and not cfg["start_date"] <= date <= cfg["end_date"]:
            reasons.append("outside_date_range")
        row["exclusion_reasons"] = reasons
        all_rows.append(row)
    if invalid_quotes:
        write_json(out / "audit/invalid_quotes.json", invalid_quotes)
        raise ValueError("Input evidence does not match source text")
    seen = {}
    eligible = []
    for row in sorted(all_rows, key=lambda r: (r.get("available_date") or "9999", r["doc_id"])):
        if not row["exclusion_reasons"]:
            if row["body_hash"] in seen:
                row["exclusion_reasons"].append("exact_duplicate")
                row["duplicate_of"] = seen[row["body_hash"]]
            else:
                eligible.append(row)
                seen[row["body_hash"]] = row["doc_id"]
    groups, pairs = near_groups(eligible, cfg["near_duplicate_threshold"])
    for row in eligible:
        row["near_group"] = groups[row["doc_id"]]
    selected = grouped_sample(eligible, cfg["sample_size"], cfg["seed"])
    if len(selected) < 4:
        raise ValueError("Fewer than four eligible documents")
    write_jsonl(out / "prepared/articles.jsonl", selected)
    write_jsonl(out / "prepared/events.jsonl", events)
    write_jsonl(out / "prepared/actions.jsonl", actions)
    write_csv(out / "audit/near_duplicate_pairs.csv", pairs, ["left", "right", "cosine"])
    write_csv(out / "audit/sample_flow.csv", [{"stage": "input", "n": len(all_rows)},
              {"stage": "eligible_after_exact_dedup", "n": len(eligible)},
              {"stage": "selected", "n": len(selected)}])
    write_csv(out / "audit/exclusions.csv", [{"doc_id": r["doc_id"], "reasons": r["exclusion_reasons"],
              "language": r["language"], "date": r.get("available_date"), "source": r["source"]}
              for r in all_rows if r["exclusion_reasons"]])
    coverage = []
    for stage, rows in [("input", all_rows), ("eligible", eligible), ("selected", selected)]:
        for dimension in ["year", "language", "source", "dyads"]:
            counts = Counter(value for row in rows for value in (
                row[dimension] if isinstance(row[dimension], list) else [row[dimension]]))
            coverage.extend({"stage": stage, "dimension": dimension, "value": k, "articles": v}
                            for k, v in sorted(counts.items()))
    write_csv(out / "audit/coverage.csv", coverage)
    # Freeze development/test groups across reruns; near-duplicate and event-linked docs stay together.
    parent = {r["doc_id"]: r["doc_id"] for r in eligible}

    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    owners = {}
    for row in eligible:
        for key in (["near:" + row["near_group"]] + ["evt:" + x for x in row["event_ids"]]
                    + row['url_identity_keys']):
            if key in owners:
                a, b = find(row["doc_id"]), find(owners[key])
                parent[max(a, b)] = min(a, b)
            else:
                owners[key] = row["doc_id"]
    review = []
    for row in selected:
        group = find(row["doc_id"])
        row["analysis_group"] = group
        split = "test" if int(digest([cfg["seed"], group])[:8], 16) % 3 == 0 else "development"
        review.append({"doc_id": row["doc_id"], "group_id": group, "split": split})
    write_jsonl(out / "audit/review_split.jsonl", review)
    write_jsonl(out / "prepared/articles.jsonl", selected)
    excluded = [r for r in all_rows if "unrelated_or_no_retained_signal" in r["exclusion_reasons"]]
    leakage_audit = grouped_sample(excluded, min(30, len(excluded)), cfg["seed"] + 1)
    write_jsonl(out / "review/excluded_sample.jsonl", [{"doc_id": r["doc_id"], "title": r["title"],
                  "text": r["text"], "exclusion_reasons": r["exclusion_reasons"],
                  "human_contains_relevant_signal": None, "missed_evidence": None} for r in leakage_audit])
    write_json(out / "audit/input_manifest.json", {"files": hashes, "config": cfg,
               "counts": {"input": len(all_rows), "eligible": len(eligible), "selected": len(selected)},
               "selection": "stratified exploration sample; not probability-weighted population estimates",
               "language_boundary": "Upstream article.lang on exact full-body match; heuristic diagnostic only",
               "evidence_quotes_verified": sum(len(r["quotes"]) for r in all_rows)})
    return selected


def make_units(rows, kind, cfg):
    units = []
    for row in rows:
        text = row["text"]
        if kind == "document":
            intervals = [(0, len(text))]
        elif kind == "segments":
            intervals = list(exact_chunks(text, cfg["segment_chars"]))
        elif kind == "evidence":
            intervals = []
            for left, right in merged_windows(row["quotes"], len(text), cfg["evidence_context_chars"]):
                intervals.extend((left+a, left+b) for a, b in exact_chunks(text[left:right], cfg["segment_chars"]))
        else:
            raise ValueError(kind)
        for start, end in intervals:
            if not text[start:end].strip():
                continue
            overlaps = [q for q in row["quotes"] if q["start"] < end and q["end"] > start]
            units.append({"unit_id": digest([row["doc_id"], kind, start, end])[:24],
                          "doc_id": row["doc_id"], "kind": kind, "start": start, "end": end,
                          "text": text[start:end], "action_ids": sorted({q["action_id"] for q in overlaps}),
                          "overlaps_evidence": bool(overlaps)})
    return units
