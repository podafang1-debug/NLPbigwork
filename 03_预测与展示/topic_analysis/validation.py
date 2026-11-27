from pathlib import Path

import numpy as np

from .common import read_json, read_jsonl, write_json


def validate(cfg):
    out = Path(cfg["output"])
    rows = read_jsonl(out / "prepared/articles.jsonl")
    by_id = {r["doc_id"]: r for r in rows}
    checked = {}
    for status in read_json(out / "run_status.json"):
        if status["status"] != "complete":
            continue
        name = status["experiment"]
        folder = out / "experiments" / name
        units = read_jsonl(folder / "units.jsonl")
        labels = np.load(folder / "labels.npy", allow_pickle=False)
        features = np.load(folder / "features.npy", allow_pickle=False)
        if len(units) != len(labels) or len(units) != len(features) or not np.isfinite(features).all():
            raise ValueError("Feature/label length or finiteness mismatch")
        for unit in units:
            row = by_id[unit["doc_id"]]
            if row["text"][unit["start"]:unit["end"]] != unit["text"]:
                raise ValueError("Source span mismatch")
        assignments = read_jsonl(folder / "article_topics.jsonl")
        if {a["doc_id"] for a in assignments} != set(by_id) or len(assignments) != len(rows):
            raise ValueError("Article coverage mismatch")
        for assignment in assignments:
            if assignment["topic_weights"] and not np.isclose(sum(assignment["topic_weights"].values()), 1):
                raise ValueError("Invalid aggregation weights")
        checked[name] = {"units": len(units), "articles": len(assignments)}
    result = {"passed": True, "experiments_checked": checked,
              "boundary": "Integrity checks only, not semantic accuracy or human review."}
    write_json(out / "acceptance.json", result)
    return result
