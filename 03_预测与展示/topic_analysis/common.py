from __future__ import annotations

import csv
import hashlib
import json
import platform
import subprocess
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def digest(value):
    if isinstance(value, bytes):
        return hashlib.sha256(value).hexdigest()
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def read_jsonl(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def write_csv(path, rows, fields=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    fields = fields or list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                             for k, v in row.items()})


def configuration(path, overrides=None):
    cfg = read_json(path)
    cfg.update(overrides or {})
    cfg["release"] = str((ROOT / cfg["release"]).resolve())
    cfg["output"] = str((ROOT / cfg["output"]).resolve())
    if cfg["scope"] not in {"related", "actions", "all"}:
        raise ValueError("scope must be related, actions or all")
    if not 0 < cfg["near_duplicate_threshold"] <= 1:
        raise ValueError("Invalid near-duplicate threshold")
    if not 0 <= cfg["online_unknown_quantile"] < 1:
        raise ValueError("Invalid unknown quantile")
    for key in ["segment_chars", "batch_size", "max_seq_length", "selected_k", "min_group_size"]:
        if cfg[key] <= 0:
            raise ValueError(f"{key} must be positive")
    return cfg


def environment():
    packages = {}
    for name in ["numpy", "pandas", "scikit-learn", "matplotlib", "torch", "transformers",
                 "sentence-transformers", "bertopic", "umap-learn", "hdbscan"]:
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    return {"python": platform.python_version(), "platform": platform.platform(),
            "packages": packages, "git_commit": commit,
            "analysis_source_sha256": {p.name: digest(p.read_bytes()) for p in sorted(Path(__file__).parent.glob("*.py"))}}
