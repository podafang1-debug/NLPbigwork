#!/usr/bin/env python3
"""Pilot a conservative article-level relevance triage model using local data only."""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import numpy as np
try:
    import torch
except ImportError:  # The project can run without the optional GPU package.
    torch = None


TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]+", re.I)
SIGNAL_RE = re.compile(
    r"sanction|embargo|boycott|tariff|export control|asset freeze|trade restriction|"
    r"entity list|investment restriction|import ban|export ban|restrict|prohibit|"
    r"block(ed|ing)? imports?|dut(y|ies)|levy|blacklist|delist|waiv(e|er)|exempt",
    re.I,
)


def read_jsonl(path: Path):
    with path.open("r", encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Malformed JSONL at {path}:{line_no}") from exc


def signal_text(candidate: dict) -> str:
    title = candidate.get("title") or ""
    body = candidate.get("text") or ""
    parts = [title, body[:1800]]
    sentences = re.split(r"(?<=[.!?])\s+|\n+", body)
    seen = set()
    for sentence in sentences:
        sentence = sentence.strip()
        if len(sentence) < 25 or not SIGNAL_RE.search(sentence):
            continue
        key = sentence.casefold()
        if key not in seen:
            parts.append(sentence[:450])
            seen.add(key)
        if len(seen) >= 14:
            break
    return "\n".join(parts)


def terms(text: str):
    words = [x.casefold() for x in TOKEN_RE.findall(text)][:5000]
    output = Counter()
    for i, word in enumerate(words):
        if len(word) > 1:
            output["u:" + word] += 1
        if i and len(word) > 1 and len(words[i - 1]) > 1:
            output["b:" + words[i - 1] + " " + word] += 1
    return output


def make_matrix(candidates: list[dict], labeled_count: int, max_features: int = 12000):
    doc_terms = [terms(signal_text(row)) for row in candidates]
    df = Counter()
    for counts in doc_terms:
        df.update(counts.keys())
    vocabulary = [term for term, _ in df.most_common(max_features)]
    indices = {term: index for index, term in enumerate(vocabulary)}
    matrix = np.zeros((len(candidates), len(vocabulary)), dtype=np.float32)
    for row_index, counts in enumerate(doc_terms):
        for term, count in counts.items():
            column = indices.get(term)
            if column is not None:
                matrix[row_index, column] = 1.0 + math.log(count)
    doc_freq = np.count_nonzero(matrix, axis=0)
    inverse = np.log((1 + len(candidates)) / (1 + doc_freq)) + 1.0
    matrix *= inverse.astype(np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    matrix /= np.maximum(norms, 1e-8)
    return matrix


def fit_predict(train_x: np.ndarray, train_y: np.ndarray, test_x: np.ndarray, seed: int = 17):
    if torch is None:
        from sklearn.linear_model import LogisticRegression

        # Match the L2 scale of the original mean-loss logistic regression.
        model = LogisticRegression(
            C=1.0 / (len(train_y) * 0.002),
            max_iter=2000,
            solver="liblinear",
            random_state=seed,
        )
        model.fit(train_x, train_y)
        return model.predict_proba(test_x)[:, 1].astype(np.float32)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    x_train = torch.as_tensor(train_x, dtype=torch.float32, device=device)
    y_train = torch.as_tensor(train_y, dtype=torch.float32, device=device)
    x_test = torch.as_tensor(test_x, dtype=torch.float32, device=device)
    weight = torch.zeros(x_train.shape[1], device=device)
    bias = torch.zeros((), device=device)
    m_w, v_w = torch.zeros_like(weight), torch.zeros_like(weight)
    m_b, v_b = torch.zeros_like(bias), torch.zeros_like(bias)
    beta1, beta2, learning_rate, epsilon = 0.9, 0.999, 0.045, 1e-8
    with torch.no_grad():
        for step in range(1, 401):
            probability = torch.sigmoid(x_train @ weight + bias)
            error = probability - y_train
            grad_w = (x_train.T @ error) / len(y_train) + 0.002 * weight
            grad_b = error.mean()
            m_w = beta1 * m_w + (1 - beta1) * grad_w
            v_w = beta2 * v_w + (1 - beta2) * grad_w.square()
            m_b = beta1 * m_b + (1 - beta1) * grad_b
            v_b = beta2 * v_b + (1 - beta2) * grad_b.square()
            corrected_m_w = m_w / (1 - beta1 ** step)
            corrected_v_w = v_w / (1 - beta2 ** step)
            corrected_m_b = m_b / (1 - beta1 ** step)
            corrected_v_b = v_b / (1 - beta2 ** step)
            weight -= learning_rate * corrected_m_w / (torch.sqrt(corrected_v_w) + epsilon)
            bias -= learning_rate * corrected_m_b / (torch.sqrt(corrected_v_b) + epsilon)
        probabilities = torch.sigmoid(x_test @ weight + bias).cpu().numpy()
    return probabilities


def stratified_folds(labels: np.ndarray, folds: int = 5, seed: int = 23):
    rng = np.random.default_rng(seed)
    buckets = [[] for _ in range(folds)]
    for label in np.unique(labels):
        indices = np.flatnonzero(labels == label)
        rng.shuffle(indices)
        for offset, index in enumerate(indices):
            buckets[offset % folds].append(int(index))
    return [np.array(sorted(bucket), dtype=np.int64) for bucket in buckets]


def threshold_result(probabilities, labels, threshold, auto_label):
    if auto_label == "unrelated":
        mask = probabilities <= threshold
        expected = 0
    else:
        mask = probabilities >= threshold
        expected = 1
    n = int(mask.sum())
    correct = int(((labels == expected) & mask).sum())
    wrong = n - correct
    return {
        "threshold": threshold,
        "auto_label": auto_label,
        "eligible": n,
        "coverage": round(n / len(labels), 4) if len(labels) else None,
        "precision": round(correct / n, 4) if n else None,
        "errors": wrong,
        "wrongly_auto_unrelated": wrong if auto_label == "unrelated" else None,
    }


def classification_metrics(probabilities, labels):
    predictions = (probabilities >= 0.5).astype(np.int8)
    tp = int(((predictions == 1) & (labels == 1)).sum())
    fp = int(((predictions == 1) & (labels == 0)).sum())
    fn = int(((predictions == 0) & (labels == 1)).sum())
    tn = int(((predictions == 0) & (labels == 0)).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "n": len(labels), "accuracy": round((tp + tn) / len(labels), 4) if len(labels) else None,
        "precision_related": round(precision, 4), "recall_related": round(recall, 4),
        "f1_related": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
        "unrelated_count": int((labels == 0).sum()), "related_count": int((labels == 1).sum()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    candidates = list(read_jsonl(args.data_dir / "candidates_1800.jsonl"))
    by_id = {row["doc_id"]: row for row in candidates}
    labeled_rows = list(read_jsonl(args.annotations))
    labels_by_id = {}
    for row in labeled_rows:
        annotation = row.get("annotation") or row
        labels = annotation.get("article_labels", [])
        labels_by_id[row["doc_id"]] = 0 if labels == ["unrelated"] else 1
    labeled_candidates = [row for row in candidates if row["doc_id"] in labels_by_id]
    labels = np.array([labels_by_id[row["doc_id"]] for row in labeled_candidates], dtype=np.int8)
    all_features = make_matrix(candidates, len(labeled_candidates))
    row_index = {row["doc_id"]: index for index, row in enumerate(candidates)}
    labeled_indices = np.array([row_index[row["doc_id"]] for row in labeled_candidates], dtype=np.int64)
    labeled_x = all_features[labeled_indices]

    fold_predictions = np.zeros(len(labels), dtype=np.float32)
    for fold, held_out in enumerate(stratified_folds(labels), 1):
        train_mask = np.ones(len(labels), dtype=bool)
        train_mask[held_out] = False
        fold_predictions[held_out] = fit_predict(labeled_x[train_mask], labels[train_mask], labeled_x[held_out], seed=fold)

    years = np.array([str(row.get("article_date") or "")[:4] for row in labeled_candidates])
    future_mask = years == "2026"
    if future_mask.any() and (~future_mask).any():
        future_probabilities = fit_predict(labeled_x[~future_mask], labels[~future_mask], labeled_x[future_mask])
    else:
        future_probabilities = np.array([], dtype=np.float32)

    full_probabilities = fit_predict(labeled_x, labels, all_features)
    output_rows = []
    for candidate, probability in zip(candidates, full_probabilities):
        rank = candidate.get("candidate_rank")
        if candidate["doc_id"] in labels_by_id:
            continue
        output_rows.append({
            "candidate_rank": rank,
            "doc_id": candidate["doc_id"],
            "article_date": candidate.get("article_date"),
            "title": candidate.get("title"),
            "probability_related": round(float(probability), 6),
            "route": "likely_unrelated_check_first" if probability <= 0.4 else (
                "likely_relevant_check_first" if probability >= 0.7 else "model_uncertain"
            ),
        })

    future_labels = labels[future_mask]
    future_report = classification_metrics(future_probabilities, future_labels) if len(future_labels) else None
    unrelated_thresholds = [0.4, 0.45, 0.5, 0.55, 0.6]
    related_thresholds = [0.7, 0.8, 0.85, 0.9]
    cv_report = classification_metrics(fold_predictions, labels)
    cv_report["auto_thresholds"] = [
        threshold_result(fold_predictions, labels, t, "unrelated") for t in unrelated_thresholds
    ] + [threshold_result(fold_predictions, labels, t, "related") for t in related_thresholds]
    cv_report["probability_range"] = {
        "min": round(float(fold_predictions.min()), 4),
        "median": round(float(np.median(fold_predictions)), 4),
        "max": round(float(fold_predictions.max()), 4),
    }
    if len(future_labels):
        future_report["auto_thresholds"] = [
            threshold_result(future_probabilities, future_labels, t, "unrelated") for t in unrelated_thresholds
        ] + [threshold_result(future_probabilities, future_labels, t, "related") for t in related_thresholds]
        future_report["probability_range"] = {
            "min": round(float(future_probabilities.min()), 4),
            "median": round(float(np.median(future_probabilities)), 4),
            "max": round(float(future_probabilities.max()), 4),
        }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    first_rank = min((row["candidate_rank"] for row in output_rows), default=None)
    last_rank = max((row["candidate_rank"] for row in output_rows), default=None)
    score_name = f"triage_scores_{first_rank}_{last_rank}.csv" if first_rank is not None else "triage_scores_empty.csv"
    score_path = args.out_dir / score_name
    with score_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["candidate_rank", "doc_id", "article_date", "title", "probability_related", "route"])
        writer.writeheader()
        writer.writerows(output_rows)
    report = {
        "task": "article-level related-vs-unrelated triage only; not event extraction",
        "training_documents": len(labeled_candidates),
        "scored_unannotated_documents": len(output_rows),
        "cv_5fold_out_of_fold": cv_report,
        "future_year_holdout_2026": future_report,
        "auto_label_policy": "Candidate routing only. No record is auto-annotated unless high-precision performance is confirmed on the held-out articles.",
        "device": ("cuda" if torch.cuda.is_available() else "cpu") if torch is not None else "cpu (scikit-learn fallback)",
        "vocabulary_size": int(all_features.shape[1]),
    }
    report_path = args.out_dir / "triage_evaluation.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"evaluation": report, "score_file": str(score_path), "report_file": str(report_path)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
