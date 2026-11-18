from __future__ import annotations

import html
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .common import read_json, read_jsonl, write_csv, write_json


def aggregate_articles(rows, units, labels):
    counts, coverage = defaultdict(Counter), Counter()
    for unit, label in zip(units, labels):
        coverage[unit["doc_id"]] += 1
        if label >= 0:
            counts[unit["doc_id"]][int(label)] += unit["end"] - unit["start"]
    result = []
    for row in rows:
        weights = counts[row["doc_id"]]
        total = sum(weights.values())
        topics = sorted(weights)
        result.append({"doc_id": row["doc_id"], "topics": topics,
                       "primary_topic": max(topics, key=lambda t: (weights[t], -t)) if topics else -1,
                       "topic_weights": {str(k): v / total for k, v in weights.items()},
                       "n_units": coverage[row["doc_id"]],
                       "status": "assigned" if topics else ("no_evidence_units" if not coverage[row["doc_id"]] else "unassigned"),
                       "weight_boundary": "Fraction of assigned source characters; not correctness probability."})
    return result


def membership_tables(rows, assignments, events, cfg):
    by_id = {a["doc_id"]: a for a in assignments}
    topics = sorted({t for a in assignments for t in a["topics"]})
    tables = {}
    core_countries = {"CHN", "USA", "JPN", "KOR", "AUS", "CAN", "MEX"}
    for dimension in ["dyads", "dyads_core7", "measure_types", "phases", "source", "year", "quarter"]:
        groups = defaultdict(list)
        for row in rows:
            if dimension in {"year", "quarter"}:
                date = row.get("available_date")
                if not date or not row.get("temporal_eligible"):
                    continue
                value = date[:4] if dimension == "year" else f"{date[:4]}Q{(int(date[5:7])-1)//3+1}"
                values = [value]
            elif dimension == "dyads_core7":
                values = [d for d in row["dyads"] if set(d.split("->")) <= core_countries]
            else:
                value = row[dimension]
                values = value if isinstance(value, list) else [value]
            for value in set(values):
                groups[value].append(row)
        output = []
        for group, members in sorted(groups.items()):
            n = len(members)
            for topic in topics:
                numerator = sum(topic in by_id[r["doc_id"]]["topics"] for r in members)
                output.append({"dimension": dimension, "group": group, "topic": topic,
                               "articles": numerator, "denominator_articles": n,
                               "share": numerator/n if n >= cfg["min_group_size"] else None,
                               "small_group": n < cfg["min_group_size"],
                               "denominator": "all selected articles in group, including unassigned",
                               "counting": "distinct doc/topic/group; multi-membership, shares need not sum to one"})
        tables[dimension] = output
    # Attribute event topics only through source spans that overlap that event's action evidence.
    # Built separately in analyze() rather than inheriting every topic in an article.
    return tables


def refresh_action_links(units, actions):
    """Relink frozen text spans to current evidence without changing topic fits."""
    by_doc = defaultdict(list)
    for action in actions:
        if action.get('analysis_eligible', True):
            by_doc[action['doc_id']].append(action)
    result=[]
    for unit in units:
        links=sorted({a['action_id'] for a in by_doc[unit['doc_id']]
                      if any(q['start'] < unit['end'] and q['end'] > unit['start']
                             for q in a['action']['evidence'])})
        result.append({**unit,'action_ids':links,'overlaps_evidence':bool(links)})
    return result


def event_topic_rows(rows, units, labels, events):
    action_topics = defaultdict(set)
    for unit, label in zip(units, labels):
        if label >= 0:
            for action_id in unit["action_ids"]:
                action_topics[action_id].add(int(label))
    selected = {r["doc_id"] for r in rows}
    result = []
    for event in events:
        if not selected.intersection(event["doc_ids"]):
            continue
        topics = sorted({t for aid in event["action_ids"] for t in action_topics[aid]})
        for topic in topics or [None]:
            result.append({"event_id": event["event_id"], "topic": topic,
                           "dyad": event["source"] + "->" + event["target"],
                           "target_scope": event["target_scope"], "phase": event["phase"],
                           "policy_date": event.get("policy_date"),
                           "first_available_date": event.get("first_available_date"),
                           "temporal_eligible": event["temporal_eligible"],
                           "strict_outcome_eligible": event["strict_outcome_eligible"],
                           "attribution": "overlap_with_event_action_evidence; broad_document_units_are_less_specific"})
    return result


def bootstrap_shares(rows, assignments, cfg):
    mapping = {a["doc_id"]: a["topics"] for a in assignments}
    topics = sorted({t for a in assignments for t in a["topics"]})
    # Resample linked report groups, not independent duplicated reports.
    groups = defaultdict(list)
    for row in rows:
        groups[row.get("analysis_group", row.get("near_group", row["doc_id"]))].append(row["doc_id"])
    values = list(groups.values())
    rng = np.random.default_rng(cfg["seed"])
    samples = defaultdict(list)
    for _ in range(cfg["bootstrap_repeats"]):
        docs = [d for i in rng.integers(len(values), size=len(values)) for d in values[i]]
        for topic in topics:
            samples[topic].append(sum(topic in mapping[d] for d in docs)/len(docs))
    return [{"topic": t, "share": sum(t in mapping[r["doc_id"]] for r in rows)/len(rows),
             "bootstrap_low": float(np.quantile(samples[t], .025)) if samples[t] else None,
             "bootstrap_high": float(np.quantile(samples[t], .975)) if samples[t] else None,
             "boundary": "Resampling variability within selected candidate sample, not population coverage uncertainty"}
            for t in topics]


def descriptive_sensitivity(rows, assignments):
    assignment = {a["doc_id"]: a for a in assignments}
    topics = sorted({t for a in assignments for t in a["topics"]})
    seen = set()
    dedup = []
    for row in sorted(rows, key=lambda r: (r.get("available_date") or "9999", r["doc_id"])):
        if row["near_group"] not in seen:
            dedup.append(row)
            seen.add(row["near_group"])
    largest = Counter(r["source"] for r in rows).most_common(1)[0][0]
    scenarios = {"all": rows, "one_report_per_near_group": dedup,
                 "without_largest_source": [r for r in rows if r["source"] != largest],
                 "with_events_only": [r for r in rows if r["event_ids"]],
                 "temporally_eligible": [r for r in rows if r.get("temporal_eligible")]}
    return [{"scenario": name, "topic": t, "articles": sum(t in assignment[r["doc_id"]]["topics"] for r in sample),
             "denominator": len(sample), "share": sum(t in assignment[r["doc_id"]]["topics"] for r in sample)/len(sample) if sample else None,
             "removed_source": largest if name == "without_largest_source" else None,
             "mode": "fixed_topics_composition_sensitivity_not_refit"}
            for name, sample in scenarios.items() for t in topics]


def draw_charts(folder, topics, tables, assignments):
    figures = folder / "figures"
    figures.mkdir(exist_ok=True)
    counts = Counter(t for a in assignments for t in a["topics"])
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.bar([str(t["topic"]) for t in topics], [counts[t["topic"]] for t in topics])
    ax.set(xlabel="Topic ID (labels in topics.json)", ylabel="Distinct articles", title="Topics in selected news sample")
    fig.tight_layout(); fig.savefig(figures / "topic_sizes.png", dpi=150); plt.close(fig)
    eligible = [r for r in tables["dyads_core7"] if not r["small_group"]]
    if eligible:
        groups = sorted({r["group"] for r in eligible})
        ids = sorted({r["topic"] for r in eligible})
        lookup = {(r["group"], r["topic"]): r["share"] for r in eligible}
        array = [[lookup.get((g, t), 0) for t in ids] for g in groups]
        fig, ax = plt.subplots(figsize=(9, max(4, len(groups)*.3)))
        plot = ax.imshow(array, aspect="auto", vmin=0, vmax=1, cmap="Blues")
        ax.set_xticks(range(len(ids)), labels=ids); ax.set_yticks(range(len(groups)), labels=groups)
        ax.set(xlabel="Topic ID", title="Within-dyad article membership share")
        fig.colorbar(plot, ax=ax); fig.tight_layout(); fig.savefig(figures / "dyad_topics.png", dpi=150); plt.close(fig)
    trend = [r for r in tables["quarter"] if not r["small_group"]]
    if trend:
        fig, ax = plt.subplots(figsize=(11, 4))
        periods = sorted({r["group"] for r in tables["quarter"]})
        for topic in topics:
            lookup = {r["group"]: r["share"] for r in trend if r["topic"] == topic["topic"]}
            ax.plot(periods, [lookup.get(p, np.nan) for p in periods], marker=".", label=str(topic["topic"]))
        ax.set(ylabel="Article membership share", title="Retrospective topic prevalence; small groups shown as gaps")
        ax.tick_params(axis="x", rotation=65); ax.legend(title="Topic", ncol=3)
        fig.tight_layout(); fig.savefig(figures / "quarterly_topics.png", dpi=150); plt.close(fig)


def analyze(rows, units, labels, assignments, topics, cfg, folder):
    folder = Path(folder)
    events = read_jsonl(Path(cfg["output"]) / "prepared/events.jsonl")
    # Common reference corpus and tokenization for keyword diagnostics across methods.
    # This lexical statistic can miss synonymous concepts; never use it as the sole ranking.
    from sklearn.feature_extraction.text import CountVectorizer
    keywords = sorted({word for t in topics for word in t["keywords"][:10]})
    coherence = []
    if keywords:
        vectorizer = CountVectorizer(vocabulary=keywords, ngram_range=(1, 2), binary=True, lowercase=True)
        presence = vectorizer.transform([r["text"] for r in rows]).toarray().astype(bool)
        index = {word: i for i, word in enumerate(keywords)}
        for topic in topics:
            scores = []
            terms = topic["keywords"][:10]
            for i, a in enumerate(terms):
                for b in terms[i+1:]:
                    left, right = presence[:, index[a]], presence[:, index[b]]
                    joint = float(np.mean(left & right))
                    if joint == 0:
                        scores.append(-1.0)
                    elif joint < 1 and left.any() and right.any():
                        scores.append(float(np.log(joint/(left.mean()*right.mean()))/-np.log(joint)))
            coherence.append({"topic": topic["topic"], "npmi": float(np.mean(scores)) if scores else None,
                              "pairs": len(scores), "reference_articles": len(rows),
                              "boundary": "Common-corpus keyword co-occurrence, not semantic ground truth."})
    write_csv(folder / "tables/topic_coherence.csv", coherence)
    write_json(folder / "tables/topic_diversity.json", {
        "unique_top10_ratio": len(keywords)/sum(len(t["keywords"][:10]) for t in topics) if topics else None,
        "boundary": "Distinct lexical terms, not semantic independence."})
    # Deterministic average-link topic hierarchy. It aids inspection, without inventing domain labels.
    vectors = np.load(folder / "features.npy", allow_pickle=False)
    centroids = {}
    for topic in topics:
        vector = vectors[np.asarray(labels) == topic["topic"]].mean(axis=0)
        centroids[topic["topic"]] = vector/max(np.linalg.norm(vector), 1e-12)
    similarity = {(a, b): float(centroids[a] @ centroids[b]) for a in centroids for b in centroids}
    write_csv(folder / "tables/topic_similarity.csv", [dict(left=a, right=b, cosine=v)
              for (a, b), v in similarity.items() if a < b])
    groups = {str(t): [t] for t in centroids}
    hierarchy = []
    while len(groups) > 1:
        names = sorted(groups)
        choices = [(sum(similarity[(a, b)] for a in groups[x] for b in groups[y])/(len(groups[x])*len(groups[y])), x, y)
                   for i, x in enumerate(names) for y in names[i+1:]]
        score, left, right = max(choices)
        parent = "merge_" + str(len(hierarchy))
        members = groups.pop(left) + groups.pop(right)
        groups[parent] = members
        hierarchy.append({"parent": parent, "children": [left, right], "leaf_topics": sorted(members),
                          "average_cosine": score, "label": None})
    write_json(folder / "hierarchy.json", hierarchy)
    tables = membership_tables(rows, assignments, events, cfg)
    for name, table in tables.items():
        write_csv(folder / "tables" / (name + ".csv"), table)
    event_rows = event_topic_rows(rows, units, labels, events)
    write_csv(folder / "tables/event_topics.csv", event_rows)
    event_counts = Counter((r["topic"], r["dyad"], r["target_scope"], r["phase"])
                           for r in event_rows if r["topic"] is not None)
    write_csv(folder / "tables/event_network.csv", [dict(topic=t, dyad=d, target_scope=s, phase=p, distinct_events=n)
              for (t, d, s, p), n in sorted(event_counts.items())])
    temporal_events = Counter((r["topic"], r["policy_date"][:4]) for r in event_rows
                             if r["topic"] is not None and r["policy_date"]
                             and r["temporal_eligible"] and r["strict_outcome_eligible"])
    write_csv(folder / "tables/strict_event_year.csv", [dict(topic=t, year=y, known_strict_events=n)
              for (t, y), n in sorted(temporal_events.items())])
    write_json(folder / "tables/event_link_coverage.json", {
        "selected_articles": len(rows), "articles_with_event_link": sum(bool(r["event_ids"]) for r in rows),
        "events_touched": len({r["event_id"] for r in event_rows}),
        "events_with_topic": len({r["event_id"] for r in event_rows if r["topic"] is not None}),
        "boundary": "Topic-linked events only, not complete sanctions incidence; event-to-topic attribution needs review."})
    write_csv(folder / "tables/topic_uncertainty.csv", bootstrap_shares(rows, assignments, cfg))
    write_csv(folder / "tables/composition_sensitivity.csv", descriptive_sensitivity(rows, assignments))
    # Missing/unassigned contents by year, source and language are explicit outputs.
    status_counts = Counter((row["year"], row["language"], a["status"]) for row, a in zip(rows, assignments))
    write_csv(folder / "tables/assignment_coverage.csv", [dict(year=y, language=l, status=s, n=n)
              for (y, l, s), n in sorted(status_counts.items())])
    cases = []
    event_by_id = {e["event_id"]: e for e in events}
    for topic in topics:
        linked = sorted({r["event_id"] for r in event_rows if r["topic"] == topic["topic"]})
        timeline = sorted([event_by_id[e] for e in linked], key=lambda e: e.get("first_available_date") or "9999")
        cases.append({"topic": topic["topic"], "label": topic["label"], "events": timeline[:15],
                      "boundary": "These events share a topic; chronological order does not prove response or causation."})
    write_json(folder / "cases.json", cases)
    # Same fixed topics across years; no independently fitted topic IDs are conflated.
    unit_rows = {r["doc_id"]: r for r in rows}
    drift = defaultdict(list)
    for unit, label in zip(units, labels):
        row = unit_rows[unit["doc_id"]]
        if label >= 0 and row.get("temporal_eligible") and row.get("available_date"):
            drift[(int(label), row["year"])].append(unit["text"])
    from sklearn.feature_extraction.text import TfidfVectorizer
    drift_rows = []
    for (topic, year), texts in sorted(drift.items()):
        doc_count = len({u["doc_id"] for u, label in zip(units, labels)
                         if int(label) == topic and unit_rows[u["doc_id"]]["year"] == year
                         and unit_rows[u["doc_id"]].get("temporal_eligible")})
        if doc_count < cfg["min_group_size"]:
            continue
        vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=3000)
        try:
            matrix = vectorizer.fit_transform(texts)
        except ValueError:
            continue
        weights = np.asarray(matrix.mean(axis=0)).ravel()
        keywords = vectorizer.get_feature_names_out()[np.argsort(weights)[::-1][:12]].tolist()
        drift_rows.append({"topic": topic, "year": year, "articles": doc_count, "keywords": keywords,
                           "boundary": "Within-period descriptive keywords; scores not comparable across vocabularies."})
    write_csv(folder / "tables/within_topic_year_keywords.csv", drift_rows)
    draw_charts(folder, topics, tables, assignments)


def report(cfg):
    out = Path(cfg["output"])
    manifest = read_json(out / "audit/input_manifest.json")
    status = read_json(out / "run_status.json")
    text = ["# 制裁新闻主题分析运行报告", "", "## 实际运行范围", "",
            f"输入 {manifest['counts']['input']} 篇，筛选后 {manifest['counts']['eligible']} 篇，本次使用 {manifest['counts']['selected']} 篇。",
            "这是候选新闻样本的回顾性探索；抽样比例、语言识别和网页缺失限制外推。",
            "", "## 实验执行状态", "", "|实验|状态|说明|", "|---|---|---|"]
    for item in status:
        text.append(f"|{item['experiment']}|{item['status']}|{item.get('message', '').replace('|','/')}|")
    for item in status:
        if item["status"] != "complete":
            continue
        folder = out / "experiments" / item["experiment"]
        metrics = read_json(folder / "metrics.json")
        topics = read_json(folder / "topics.json")
        text += ["", "## " + item["experiment"], "", f"单元数：{metrics['n_units']}；主题数：{metrics['topics']}；未分配单元比例：{metrics['outlier_fraction']:.1%}。",
                 f"文章覆盖：{metrics['assigned_articles']}/{metrics['articles']}。内部轮廓系数：{metrics['silhouette_own_space']}（仅本表示空间诊断）。",
                 "", "主题名称为自动关键词，尚未人工确认；片段字符占比与聚类分数均不是正确概率。", ""]
        for topic in topics:
            text.append(f"- T{topic['topic']}：{topic['label']}；{topic['n_articles']}篇文章。")
        text += ["", f"![主题规模](experiments/{item['experiment']}/figures/topic_sizes.png)"]
    text += ["", "## 统计解释与未完成验证", "",
             "- 国家对、措施和主题均可多重归属，份额不要求加总为1。小样本组份额留空，不补零。",
             "- 时间趋势只使用 temporal_eligible 且日期已知的文章；政策时间与报道可用时间分别保存。",
             "- 事件主题由覆盖其动作证据的单元映射；全文单元的事件归属较粗，需人工核验。",
             "- bootstrap区间仅描述样本内重采样变动，不覆盖抓取缺失和候选选择偏差。",
             "- review目录是待人工填写的材料；没有填写之前，不报告人工准确率或多标签F1。",
             "- llm_requests目录是待执行的大模型任务；未配置服务时，不声称已完成模型命名或审校。",
             "- 本模块未训练未来30天风险模型，不制造负例；online命令仅评估冻结主题对后续报道的分配。",
             "", "## 复现", "", "配置、输入哈希和软件版本见 audit；实验配置和向量元信息见各实验目录。"]
    markdown = "\n".join(text) + "\n"
    (out / "report.md").write_text(markdown, encoding="utf-8")
    # Standalone, escaped local report; no CDN, no raw article HTML execution.
    content = "<html lang='zh'><meta charset='utf-8'><title>主题分析报告</title><style>body{max-width:1100px;margin:40px auto;font:16px/1.7 sans-serif;padding:20px}pre{white-space:pre-wrap}img{max-width:100%}</style><pre>" + html.escape(markdown) + "</pre>"
    for item in status:
        if item["status"] == "complete":
            for image in sorted((out / "experiments" / item["experiment"] / "figures").glob("*.png")):
                content += f"<h3>{html.escape(item['experiment'])}: {html.escape(image.stem)}</h3><img src='{html.escape(image.relative_to(out).as_posix())}'>"
    (out / "report.html").write_text(content + "</html>", encoding="utf-8")
