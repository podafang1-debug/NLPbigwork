#!/usr/bin/env python3
"""Compare adjudicated article annotations against model outputs."""
from __future__ import annotations

import argparse
import json
import unicodedata
from collections import Counter
from pathlib import Path


def rows(path):
    with path.open("r", encoding="utf-8") as stream:
        for n, line in enumerate(stream, 1):
            if line.strip():
                yield json.loads(line)


def annotation(row):
    return row.get("annotation") or row


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4), "support": tp + fn}


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def action_key(item, include_direction=True):
    key = [
        norm(item.get("action_type")), norm(item.get("status")), norm(item.get("target_entity_type")),
        norm(item.get("target_entity")), tuple(sorted(norm(x) for x in item.get("measure_types", []))),
        norm(item.get("is_new_or_upgrade")),
    ]
    if include_direction:
        key.extend([
            norm(item.get("imposer_country_iso3") or item.get("imposer")),
            norm(item.get("target_country_iso3") or item.get("target_entity_country_iso3") or item.get("target_country")),
        ])
    return tuple(key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, required=True, help="Adjudicated JSONL: one object per doc_id with annotation")
    parser.add_argument("--pred", type=Path, required=True, help="Model JSONL: one object per doc_id with annotation")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", choices=["train", "validation", "historical_test", "latest_period_diagnostic_not_prospective"], help="Optionally restrict scoring to this frozen time split")
    args = parser.parse_args()
    gold_rows = {x["doc_id"]: x for x in rows(args.gold)}
    pred_rows = {x["doc_id"]: x for x in rows(args.pred)}
    if args.split:
        gold_rows = {key: row for key, row in gold_rows.items() if row.get("model_time_split") == args.split}
    gold = {key: annotation(row) for key, row in gold_rows.items()}
    pred = {key: annotation(row) for key, row in pred_rows.items()}
    shared = sorted(set(gold) & set(pred))
    labels = sorted({label for key in shared for label in gold[key].get("article_labels", []) + pred[key].get("article_labels", [])})
    per_label = {}
    micro = Counter()
    exact = 0
    for key in shared:
        gs, ps = set(gold[key].get("article_labels", [])), set(pred[key].get("article_labels", []))
        exact += gs == ps
        micro["tp"] += len(gs & ps)
        micro["fp"] += len(ps - gs)
        micro["fn"] += len(gs - ps)
    for label in labels:
        tp = fp = fn = 0
        for key in shared:
            gs, ps = set(gold[key].get("article_labels", [])), set(pred[key].get("article_labels", []))
            tp += label in gs and label in ps
            fp += label not in gs and label in ps
            fn += label in gs and label not in ps
        per_label[label] = prf(tp, fp, fn)

    # Event-level exact key scoring is conservative: actions must agree on
    # action/status/imposer/target-country/newness to count as a match.
    action_tp = action_fp = action_fn = evidence_supported = evidence_total = 0
    direction_correct = direction_scored = aligned_action_count = 0
    for key in shared:
        gold_actions = [x for x in gold[key].get("actions", []) if isinstance(x, dict)]
        pred_actions = [x for x in pred[key].get("actions", []) if isinstance(x, dict)]
        gs = Counter(action_key(x) for x in gold_actions)
        ps = Counter(action_key(x) for x in pred_actions)
        action_tp += sum((gs & ps).values())
        action_fp += sum((ps - gs).values())
        action_fn += sum((gs - ps).values())
        gold_by_alignment = {}
        pred_by_alignment = {}
        for action in gold_actions:
            gold_by_alignment.setdefault(action_key(action, include_direction=False), []).append(action)
        for action in pred_actions:
            pred_by_alignment.setdefault(action_key(action, include_direction=False), []).append(action)
        for align_key in set(gold_by_alignment) & set(pred_by_alignment):
            for gold_action, pred_action in zip(gold_by_alignment[align_key], pred_by_alignment[align_key]):
                aligned_action_count += 1
                gold_imposer = gold_action.get("imposer_country_iso3")
                pred_imposer = pred_action.get("imposer_country_iso3")
                gold_target = gold_action.get("target_country_iso3") or gold_action.get("target_entity_country_iso3")
                pred_target = pred_action.get("target_country_iso3") or pred_action.get("target_entity_country_iso3")
                if gold_imposer and pred_imposer and gold_target and pred_target:
                    direction_scored += 1
                    direction_correct += (gold_imposer == pred_imposer and gold_target == pred_target)
        body = gold_rows[key].get("body") or ""
        for action in pred[key].get("actions", []):
            for ev in action.get("evidence", []):
                quote = ev.get("quote") or ""
                if quote:
                    evidence_total += 1
                    evidence_supported += quote in body

    report = {
        "gold_documents": len(gold),
        "predicted_documents": len(pred),
        "matched_documents": len(shared),
        "article_label_micro": prf(micro["tp"], micro["fp"], micro["fn"]),
        "article_label_exact_match": round(exact / len(shared), 4) if shared else None,
        "per_label": per_label,
        "action_tuple_exact": prf(action_tp, action_fp, action_fn),
        "direction_accuracy": {
            "accuracy": round(direction_correct / direction_scored, 4) if direction_scored else None,
            "scored_actions_with_both_country_codes": direction_scored,
            "aligned_actions_before_country_code_filter": aligned_action_count,
        },
        "predicted_evidence_quote_substring_rate": round(evidence_supported / evidence_total, 4) if evidence_total else None,
        "missing_gold_docs": sorted(set(gold) - set(pred)),
        "extra_prediction_docs": sorted(set(pred) - set(gold)),
        "scored_split": args.split or "all rows supplied",
        "warning": "Metrics must be computed on the frozen adjudicated test split; the model's own outputs are not ground truth.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
