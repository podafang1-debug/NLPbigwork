#!/usr/bin/env python3
"""Assemble, de-duplicate, and schema-normalize assistant annotation batches."""
from __future__ import annotations

import argparse
import difflib
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path


# Two rows in batch 0042 carry the doc_id from ranks 448/449, while their
# article dates and notes identify the intended articles at ranks 458/459.
MISATTRIBUTED_DOC_OVERRIDES = {
    ("c9b446a2cff001becdc82e545f60bc78ace98036c36e66b80cbb7d1965fe3e20", "2026-07-08"): 458,
    ("07c15b825dfa100766c33c95c635b2bcb7cd5a667cf155906215aeae9bf6575b", "2021-12-25"): 459,
}

ARTICLE_LABEL_MAP = {"proposed_or_review": "threat_or_preparation"}
MEASURE_MAP = {
    "export_control": "export_control_or_entity_list",
    "transaction_ban": "financial_or_asset_freeze",
    "asset_freeze": "financial_or_asset_freeze",
    "port_fee": "shipping_or_transport",
    "investment_restriction": "investment",
    "trade_facilitation": "other_economic",
    "tax_relief": "other_economic",
}
TARGET_TYPE_MAP = {
    "person_and_entity": "mixed",
    "transaction": "unknown",
    "investment": "unknown",
    "policy": "unknown",
    "government": "unknown",
}

ALLOWED = {
    "article_labels": {
        "new_policy_action", "threat_or_preparation", "relief_or_reversal",
        "historical_only", "unrelated", "uncertain",
    },
    "action_type": {
        "impose_or_announce", "threaten", "propose_or_review", "investigate",
        "expand_or_extend", "modify_or_delay", "ease_or_exempt",
        "suspend_or_remove", "historical_reference", "other", "uncertain",
    },
    "status": {
        "threatened", "proposed", "under_review", "investigated", "announced",
        "implemented", "expanded", "extended", "modified", "delayed",
        "exempted", "suspended", "removed", "withdrawn", "historical", "uncertain",
    },
    "target_entity_type": {"country", "entity_or_company", "sector", "person", "product", "mixed", "unknown"},
    "measure_types": {
        "trade_restriction", "tariff", "financial_or_asset_freeze",
        "export_control_or_entity_list", "investment", "energy_or_resources",
        "shipping_or_transport", "other_economic", "uncertain",
    },
    "is_new_or_upgrade": {"yes", "no", "uncertain"},
    "attribution": {"official", "named_report", "anonymous_report", "analyst_opinion", "media_narration", "unclear"},
    "confidence": {"high", "medium", "low"},
    "date_precision": {"day", "month", "year", "unknown"},
}

ACTION_REQUIRED = {
    "action_type", "status", "imposer", "imposer_country_iso3", "target_entity",
    "target_entity_type", "target_entity_country_iso3", "target_country",
    "target_country_iso3", "measure_types", "industry_or_product", "is_new_or_upgrade",
    "announced_date", "effective_date", "deadline_date", "speaker", "attribution",
    "conditional_or_negated", "evidence", "confidence",
}


def read_jsonl(path: Path):
    with path.open("r", encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Malformed JSONL at {path}:{line_no}") from exc


def write_jsonl(path: Path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def partial_date(value):
    if not isinstance(value, str):
        return None
    if re.fullmatch(r"\d{4}", value):
        return "year"
    if re.fullmatch(r"\d{4}-\d{2}", value):
        return "month"
    if re.fullmatch(r"\d{4}-\d{4}", value):
        return "year"
    try:
        date.fromisoformat(value)
        return "day"
    except ValueError:
        return None


def best_exact_span(quote: str, body: str):
    """Return a very high-confidence exact source span for a slightly damaged quote."""
    length = len(quote)
    if length < 35:
        return None
    anchors = []
    offsets = sorted(set((0, max(0, length // 3), max(0, 2 * length // 3), max(0, length - 20))))
    for offset in offsets:
        anchor = quote[offset:offset + 20]
        if len(anchor) < 12:
            continue
        pos = body.find(anchor)
        while pos >= 0:
            anchors.append(pos - offset)
            pos = body.find(anchor, pos + 1)
    if not anchors:
        return None
    best_score, best_start, best_length = 0.0, None, None
    for estimated_start in set(anchors):
        for start in range(max(0, estimated_start - 2), min(len(body) - 20, estimated_start + 2) + 1):
            for delta in range(-5, 6):
                span_length = length + delta
                if span_length < 20 or start + span_length > len(body):
                    continue
                candidate = body[start:start + span_length]
                score = difflib.SequenceMatcher(None, quote, candidate, autojunk=True).ratio()
                if score > best_score:
                    best_score, best_start, best_length = score, start, span_length
    if best_score >= 0.95:
        return best_start, best_start + best_length, best_score
    return None


def normalize_annotation(source: dict, body: str, rank: int, audit: dict):
    nested = isinstance(source.get("annotation"), dict)
    ann = source.get("annotation") if nested else source
    ann = json.loads(json.dumps(ann, ensure_ascii=False))
    if not nested:
        for metadata_field in ("doc_id", "article_date", "_source_file"):
            ann.pop(metadata_field, None)
    ann["article_labels"] = list(dict.fromkeys(
        ARTICLE_LABEL_MAP.get(label, label) for label in ann.get("article_labels", [])
    ))
    audit["article_label_mappings"].update(
        {old: 1 for old, new in ARTICLE_LABEL_MAP.items()
         if old in (source.get("annotation") or source).get("article_labels", [])}
    )

    partial_values = []
    for action_index, action in enumerate(ann.get("actions", [])):
        action_partial_precisions = []
        old_type = action.get("target_entity_type")
        if old_type == "country_or_region":
            target = str(action.get("target_entity") or "")
            action["target_entity_type"] = "mixed" if re.search(r"\b(and|,|;|、)\b", target, re.I) else "country"
            audit["target_type_mappings"][old_type] += 1
        elif old_type in TARGET_TYPE_MAP:
            action["target_entity_type"] = TARGET_TYPE_MAP[old_type]
            audit["target_type_mappings"][old_type] += 1

        old_measures = action.get("measure_types", [])
        mapped = [MEASURE_MAP.get(value, value) for value in old_measures]
        for old, new in zip(old_measures, mapped):
            if old != new:
                audit["measure_type_mappings"][old] += 1
        action["measure_types"] = list(dict.fromkeys(mapped))

        if action.get("attribution") in {"analyst", "opinion"}:
            audit["attribution_mappings"][action["attribution"]] += 1
            action["attribution"] = "analyst_opinion"

        for field in ("action_type", "status", "target_entity_type", "is_new_or_upgrade", "attribution", "confidence"):
            if action.get(field) not in ALLOWED[field]:
                raise ValueError(f"rank {rank} action {action_index}: unsupported {field}={action.get(field)!r}")
        if any(value not in ALLOWED["measure_types"] for value in action["measure_types"]):
            raise ValueError(f"rank {rank} action {action_index}: unsupported measure type")

        for field in ("announced_date", "effective_date", "deadline_date"):
            value = action.get(field)
            precision = partial_date(value)
            if value and precision in {"year", "month"}:
                partial_values.append(f"{field}={value}")
                action_partial_precisions.append(precision)
                action[field] = None
                audit["partial_dates_cleared"][precision] += 1
            elif value and precision is None:
                partial_values.append(f"{field}={value}")
                action_partial_precisions.append("unknown")
                action[field] = None
                audit["unparseable_dates"].append({"rank": rank, "action": action_index, "field": field, "value": value})

        date_precisions = [partial_date(source_date) for source_date in (
            action.get("announced_date"), action.get("effective_date"), action.get("deadline_date")
        ) if source_date]
        known_precisions = [p for p in date_precisions + action_partial_precisions if p]
        if "day" in known_precisions:
            action["date_precision"] = "day"
        elif "month" in known_precisions:
            action["date_precision"] = "month"
        elif "year" in known_precisions:
            action["date_precision"] = "year"
        elif known_precisions:
            action["date_precision"] = "unknown"
        elif action.get("date_precision") not in ALLOWED["date_precision"]:
            action["date_precision"] = "unknown"
            audit["invalid_date_precision_mappings"] += 1

        for field in ("imposer_country_iso3", "target_entity_country_iso3", "target_country_iso3"):
            value = action.get(field)
            if value is not None and not re.fullmatch(r"[A-Z]{3}", str(value)):
                audit["invalid_iso_codes_cleared"][str(value)] += 1
                action[field] = None

        action.setdefault("response_to_action_ids", [])
        for evidence_index, evidence in enumerate(action.get("evidence", [])):
            quote = evidence.get("quote") if isinstance(evidence, dict) else None
            if not isinstance(quote, str) or not quote:
                audit["unresolved_evidence"].append({"rank": rank, "action": action_index, "evidence": evidence_index, "reason": "missing_quote"})
                continue
            start = body.find(quote)
            if start < 0:
                repaired = best_exact_span(quote, body)
                if repaired:
                    start, end, score = repaired
                    old_quote = quote
                    evidence["quote"] = body[start:end]
                    audit["evidence_repairs"].append({"rank": rank, "action": action_index, "evidence": evidence_index, "similarity": round(score, 4), "old_quote": old_quote, "new_quote": evidence["quote"]})
                else:
                    audit["unresolved_evidence"].append({"rank": rank, "action": action_index, "evidence": evidence_index, "quote": quote})
                    continue
            else:
                end = start + len(quote)
            evidence["start"], evidence["end"] = start, end
            audit["evidence_with_offsets"] += 1

    if partial_values:
        old_note = ann.get("annotator_notes", "")
        new_note = "保留原文的非完整日期精度：" + "; ".join(partial_values)
        ann["annotator_notes"] = (old_note + "\n" + new_note).strip()
    if audit["unresolved_evidence"]:
        current = ann.get("quality_flags", [])
        unresolved_here = sum(item.get("rank") == rank for item in audit["unresolved_evidence"])
        if unresolved_here:
            current.append(f"{unresolved_here} 条证据引文尚未能与正文逐字定位；原判定保留，未自动改写引文。")
        ann["quality_flags"] = current

    extra = set(ann) - {"article_labels", "actions", "annotation_status", "quality_flags", "annotator_notes"}
    if extra:
        raise ValueError(f"rank {rank}: unsupported annotation fields {sorted(extra)}")
    if ann.get("annotation_status") != "complete":
        raise ValueError(f"rank {rank}: annotation_status must be complete")
    if not set(ann.get("article_labels", [])).issubset(ALLOWED["article_labels"]):
        raise ValueError(f"rank {rank}: unsupported article label")
    for action_index, action in enumerate(ann.get("actions", [])):
        missing = ACTION_REQUIRED - set(action)
        if missing:
            raise ValueError(f"rank {rank} action {action_index}: missing fields {sorted(missing)}")
        if not isinstance(action.get("conditional_or_negated"), bool):
            raise ValueError(f"rank {rank} action {action_index}: conditional_or_negated must be boolean")
        if not isinstance(action.get("evidence"), list):
            raise ValueError(f"rank {rank} action {action_index}: evidence must be a list")
    return ann


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--through-rank", type=int, default=460)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--audit", type=Path)
    args = parser.parse_args()
    data_dir = args.data_dir
    output = args.output or data_dir / f"assistant_annotations_1_{args.through_rank}_canonical.jsonl"
    audit_path = args.audit or data_dir / f"assistant_annotations_1_{args.through_rank}_audit.json"

    candidates = list(read_jsonl(data_dir / "candidates_1800.jsonl"))
    by_id = {row["doc_id"]: row for row in candidates}
    by_rank = {row["candidate_rank"]: row for row in candidates}
    rows_by_rank = {}
    duplicate_rows = []
    article_date_mismatches = []
    override_count = 0

    for path in sorted(data_dir.glob("assistant_annotations_batch_*.jsonl")):
        for row in read_jsonl(path):
            source_id = row.get("doc_id")
            source_date = row.get("article_date")
            override_rank = MISATTRIBUTED_DOC_OVERRIDES.get((source_id, source_date))
            if override_rank is not None:
                candidate = by_rank.get(override_rank)
                if not candidate or candidate.get("article_date") != source_date:
                    raise ValueError(f"Override no longer matches candidate rank {override_rank}")
                override_count += 1
            else:
                candidate = by_id.get(source_id)
                if candidate is None:
                    raise ValueError(f"Unknown doc_id in {path.name}: {source_id}")
                if source_date and candidate.get("article_date") != source_date:
                    article_date_mismatches.append({
                        "rank": candidate["candidate_rank"],
                        "source_date": source_date,
                        "candidate_date": candidate.get("article_date"),
                        "source_file": path.name,
                    })
            rank = candidate["candidate_rank"]
            if rank > args.through_rank:
                continue
            if rank in rows_by_rank:
                duplicate_rows.append({"rank": rank, "kept_from": rows_by_rank[rank]["_source_file"], "duplicate_from": path.name})
                continue
            copied = json.loads(json.dumps(row, ensure_ascii=False))
            copied["doc_id"] = candidate["doc_id"]
            copied["article_date"] = candidate.get("article_date")
            copied["_source_file"] = path.name
            rows_by_rank[rank] = copied

    missing = [rank for rank in range(1, args.through_rank + 1) if rank not in rows_by_rank]
    if missing:
        raise ValueError(f"Missing candidate ranks: {missing[:30]}")

    audit = {
        "through_rank": args.through_rank,
        "documents": args.through_rank,
        "misattributed_rows_reassigned": override_count,
        "article_date_mismatches_corrected_from_candidate_metadata": article_date_mismatches,
        "duplicate_rows_skipped": duplicate_rows,
        "article_label_mappings": Counter(),
        "target_type_mappings": Counter(),
        "measure_type_mappings": Counter(),
        "attribution_mappings": Counter(),
        "partial_dates_cleared": Counter(),
        "unparseable_dates": [],
        "invalid_iso_codes_cleared": Counter(),
        "invalid_date_precision_mappings": 0,
        "evidence_with_offsets": 0,
        "evidence_repairs": [],
        "unresolved_evidence": [],
    }
    output_rows = []
    for rank in range(1, args.through_rank + 1):
        source = rows_by_rank[rank]
        candidate = by_rank[rank]
        annotation = normalize_annotation(source, candidate.get("text") or "", rank, audit)
        output_rows.append({
            "doc_id": candidate["doc_id"],
            "candidate_rank": rank,
            "article_date": candidate.get("article_date"),
            "model_time_split": candidate.get("model_time_split"),
            "source_url": candidate.get("url"),
            "annotation": annotation,
        })

    audit["actions"] = sum(len(row["annotation"]["actions"]) for row in output_rows)
    audit["evidence_quotes_total"] = sum(
        len(action.get("evidence", []))
        for row in output_rows for action in row["annotation"]["actions"]
    )
    audit["evidence_exact_or_repaired"] = audit["evidence_with_offsets"]
    audit["evidence_unresolved_count"] = len(audit["unresolved_evidence"])
    audit["article_label_mappings"] = dict(audit["article_label_mappings"])
    audit["target_type_mappings"] = dict(audit["target_type_mappings"])
    audit["measure_type_mappings"] = dict(audit["measure_type_mappings"])
    audit["attribution_mappings"] = dict(audit["attribution_mappings"])
    audit["partial_dates_cleared"] = dict(audit["partial_dates_cleared"])
    audit["invalid_iso_codes_cleared"] = dict(audit["invalid_iso_codes_cleared"])

    output.parent.mkdir(parents=True, exist_ok=True)
    write_jsonl(output, output_rows)
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(output), "audit": str(audit_path), "documents": len(output_rows),
        "actions": audit["actions"], "evidence_quotes": audit["evidence_quotes_total"],
        "evidence_exact_or_repaired": audit["evidence_exact_or_repaired"],
        "evidence_unresolved": audit["evidence_unresolved_count"],
        "evidence_repaired": len(audit["evidence_repairs"]),
        "misattributed_rows_reassigned": override_count,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
