#!/usr/bin/env python3
"""Fill evidence character offsets by locating verbatim quotes in article text."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def read_jsonl(path):
    with path.open("r", encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Malformed JSONL at {path}:{line_no}") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--articles-index", type=Path, help="Optional index for rows without an embedded body")
    args = parser.parse_args()
    bodies = {}
    if args.articles_index:
        bodies = {row["doc_id"]: row.get("text") or "" for row in read_jsonl(args.articles_index)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    error_path = args.output.with_suffix(args.output.suffix + ".errors.jsonl")
    normalized = failed = changed = 0
    with args.output.open("w", encoding="utf-8", newline="\n") as out, error_path.open("w", encoding="utf-8", newline="\n") as errors:
        for row in read_jsonl(args.input):
            copied = json.loads(json.dumps(row, ensure_ascii=False))
            ann = copied.get("annotation") if isinstance(copied.get("annotation"), dict) else copied
            body = copied.get("body") or bodies.get(copied.get("doc_id"), "")
            row_errors = []
            for action_i, action in enumerate(ann.get("actions", []) if isinstance(ann, dict) else []):
                for evidence_i, evidence in enumerate(action.get("evidence", []) if isinstance(action, dict) else []):
                    quote = evidence.get("quote") if isinstance(evidence, dict) else None
                    if not isinstance(quote, str) or not quote:
                        row_errors.append({"action_index": action_i, "evidence_index": evidence_i, "reason": "missing_quote"})
                        continue
                    current_start = evidence.get("start")
                    if isinstance(current_start, int) and body[current_start:current_start + len(quote)] == quote:
                        start = current_start
                    else:
                        start = body.find(quote)
                    if start < 0:
                        row_errors.append({"action_index": action_i, "evidence_index": evidence_i, "reason": "quote_not_found_in_body", "quote": quote})
                        continue
                    if evidence.get("start") != start or evidence.get("end") != start + len(quote):
                        changed += 1
                    evidence["start"], evidence["end"] = start, start + len(quote)
                    normalized += 1
            if row_errors:
                failed += len(row_errors)
                errors.write(json.dumps({"doc_id": copied.get("doc_id"), "errors": row_errors}, ensure_ascii=False) + "\n")
            out.write(json.dumps(copied, ensure_ascii=False, separators=(",", ":")) + "\n")
    summary = {"evidence_spans_normalized": normalized, "offsets_added_or_corrected": changed, "unresolved_quotes": failed, "error_file": str(error_path)}
    summary_path = args.output.with_suffix(args.output.suffix + ".summary.json")
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
