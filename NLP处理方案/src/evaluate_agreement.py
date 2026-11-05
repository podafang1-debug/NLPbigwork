#!/usr/bin/env python3
"""Measure paired annotator agreement for article labels and action tuples."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def read_rows(path):
    result = {}
    with path.open("r", encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                row = json.loads(line)
                ann = row.get("annotation")
                if isinstance(ann, dict):
                    result[row.get("doc_id")] = ann
    return result


def label_agreement(a, b, label):
    n = len(a)
    if not n:
        return {"pair_count": 0, "cohen_kappa": None, "raw_agreement": None}
    a_yes = sum(label in x.get("article_labels", []) for x in a)
    b_yes = sum(label in x.get("article_labels", []) for x in b)
    both_yes = sum(label in x.get("article_labels", []) and label in y.get("article_labels", []) for x, y in zip(a, b))
    both_no = sum(label not in x.get("article_labels", []) and label not in y.get("article_labels", []) for x, y in zip(a, b))
    observed = (both_yes + both_no) / n
    pa, pb = a_yes / n, b_yes / n
    expected = pa * pb + (1 - pa) * (1 - pb)
    return {
        "pair_count": n,
        "annotator_left_positive": a_yes,
        "annotator_right_positive": b_yes,
        "both_positive": both_yes,
        "both_negative": both_no,
        "raw_agreement": round(observed, 4),
        "cohen_kappa": round((observed - expected) / (1 - expected), 4) if expected < 1 else None,
    }


def action_tuple(item):
    return (
        str(item.get("action_type") or "").casefold(),
        str(item.get("status") or "").casefold(),
        str(item.get("imposer_country_iso3") or item.get("imposer") or "").casefold(),
        str(item.get("target_country_iso3") or item.get("target_entity_country_iso3") or item.get("target_entity") or "").casefold(),
        tuple(sorted(str(x).casefold() for x in item.get("measure_types", []))),
        str(item.get("is_new_or_upgrade") or "").casefold(),
    )


def pair_report(left, right):
    shared = sorted(set(left) & set(right))
    l_ann = [left[key] for key in shared]
    r_ann = [right[key] for key in shared]
    labels = sorted({label for x in l_ann + r_ann for label in x.get("article_labels", [])})
    per_label = {label: label_agreement(l_ann, r_ann, label) for label in labels}
    exact_labels = sum(set(x.get("article_labels", [])) == set(y.get("article_labels", [])) for x, y in zip(l_ann, r_ann))
    tp = fp = fn = 0
    for x, y in zip(l_ann, r_ann):
        xs = {action_tuple(a) for a in x.get("actions", []) if isinstance(a, dict)}
        ys = {action_tuple(a) for a in y.get("actions", []) if isinstance(a, dict)}
        tp += len(xs & ys)
        fp += len(ys - xs)
        fn += len(xs - ys)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "paired_articles": len(shared),
        "article_label_exact_match": round(exact_labels / len(shared), 4) if shared else None,
        "article_label_cohen_kappa": per_label,
        "action_tuple_exact": {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
            "matched_action_tuples": tp,
            "unmatched_left": fn,
            "unmatched_right": fp,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotator", action="append", required=True, metavar="NAME=FILE", help="Repeat for annotator JSONL files")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    annotators = {}
    for spec in args.annotator:
        if "=" not in spec:
            raise SystemExit("Each --annotator must be NAME=FILE")
        name, filename = spec.split("=", 1)
        annotators[name] = read_rows(Path(filename))
    names = sorted(annotators)
    reports = {}
    for i, left in enumerate(names):
        for right in names[i + 1:]:
            reports[f"{left}_vs_{right}"] = pair_report(annotators[left], annotators[right])
    output = {
        "pairwise_results": reports,
        "warning": "Use the frozen annotation guide; report pilot agreement before revising it and main-set agreement after adjudication. Cohen's kappa is unstable for very rare labels, so include raw agreement and counts.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
