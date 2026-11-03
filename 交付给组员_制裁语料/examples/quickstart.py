#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
quickstart.py —— 制裁语料读取示例（给下游 NLP 成员）

直接运行即可：
    python3 examples/quickstart.py

它做四件事：
    1. 找到主数据文件（自动在几个常见相对位置里找）
    2. 打印数据规模与正文覆盖率
    3. 打印国家组合分布（你会看到中美、美加、美墨、中澳是主力）
    4. 随机抽 10 条打印出来，方便你直观判断 CAMEO 误报比例
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

# ---- 自动定位主数据文件 ----
# 同时相对"当前工作目录"和"本脚本所在目录"去找，这样无论从哪里运行都能找到。
_HERE = Path(__file__).resolve().parent
_RELS = [
    Path("数据/sanction_event_article.jsonl"),
    Path("../数据/sanction_event_article.jsonl"),
    Path("data/final/sanction_event_article.jsonl"),
    Path("../data/final/sanction_event_article.jsonl"),
    Path("sanction_event_article.jsonl"),
]
CANDIDATES: list[Path] = []
for r in _RELS:
    CANDIDATES.append(Path.cwd() / r)      # 相对当前目录
    CANDIDATES.append((_HERE / r).resolve())  # 相对脚本目录

DATA = next((p for p in CANDIDATES if p.exists()), None)
if DATA is None:
    print("❌ 没找到 sanction_event_article.jsonl。")
    print("   请在交付包根目录下运行：python3 examples/quickstart.py")
    print("   或手动修改本脚本顶部的 DATA 路径。")
    sys.exit(1)

print(f"数据文件: {DATA.resolve()}\n")

# =========================================================================
# 1. 读取（一行一条 JSON）
# =========================================================================
df = pd.read_json(DATA, lines=True)
print(f"事件总数: {len(df):,}")

# =========================================================================
# 2. 展平嵌套字段
# =========================================================================
flat = pd.json_normalize(df.to_dict("records"))

# ⚠️ 关键：先按正文质量过滤，否则空文本/导航菜单会污染训练
flat["text_quality"] = flat["article.text_quality"].fillna("")
print("正文质量分级:")
print(flat["text_quality"].value_counts().to_string())
use = flat[flat["text_quality"] == "full"].copy()
print(f"\n质量达标的可用样本: {len(use):,} / {len(flat):,} "
      f"({len(use) / max(len(flat), 1) * 100:.1f}%)")
print(f"事件日期范围: {flat['event_date'].min()} ~ {flat['event_date'].max()}")
print(f"CAMEO 码分布:\n{flat['cameo.code'].value_counts().to_string()}\n")

# 抓取状态分布（想调严/调宽覆盖率时看这个）
print("抓取状态分布（过滤前）:")
print(flat["article.fetch_status"].value_counts().to_string())
print()

# ---- 原文语言分布（数据里已带好语言标签，无需自己识别）----
print("=" * 68)
print("原文语言分布（按可用样本统计）")
print("=" * 68)
lang_tbl = (use.groupby(["article.lang", "article.lang_zh"]).size()
               .sort_values(ascending=False))
for (code, zh), n in lang_tbl.items():
    print(f"  {str(code):8} {str(zh):10} {n:6,}")
print("\n  提示：语种混杂，单语模型请先过滤，例如")
print("        use = use[use['article.lang'] == 'en']")
print()

# 抓取来源分布（看有多少是走存档回退拿到的）
if "article.fetch_source" in use.columns:
    print("抓取来源:")
    print(use["article.fetch_source"].value_counts().to_string())
    print()

# =========================================================================
# 3. 国家组合分布
# =========================================================================
print("=" * 68)
print("国家组合 Top 15（按事件数）")
print("=" * 68)
top = (use.groupby("dyad.pair").size()
          .sort_values(ascending=False).head(15))
for pair, n in top.items():
    print(f"  {pair:14s} {n:6,}")

# =========================================================================
# 4. 随机抽样人工看（感受 CAMEO 误报比例）
# =========================================================================
print()
print("=" * 68)
print("随机 10 条（请人工判断：哪些其实不是国际经济制裁？）")
print("=" * 68)
sample = use.sample(min(10, len(use)), random_state=0)
for i, (_, r) in enumerate(sample.iterrows(), 1):
    title = str(r.get("article.title", ""))[:95]
    body = str(r.get("article.text", ""))[:170].replace("\n", " ")
    print(f"\n[{i}] {r['event_date']}  CAMEO={r['cameo.code']}  "
          f"{r['dyad.directed']}  关键词命中={r['article.kw_hits']}  "
          f"相关性={r['article.relevance']}")
    print(f"    标题: {title}")
    print(f"    正文: {body}...")

# =========================================================================
# 5. 训练/测试划分必须按 URL 分组（防止同一篇文章泄漏到两边）
# =========================================================================
print()
print("=" * 68)
print("训练/测试划分示例（按 article.url 分组，防止信息泄漏）")
print("=" * 68)
try:
    from sklearn.model_selection import GroupShuffleSplit
    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    tr, te = next(gss.split(use, groups=use["article.url"]))
    print(f"  训练集 {len(tr):,} 条 / 测试集 {len(te):,} 条")
    print(f"  两者 URL 是否有交集: "
          f"{bool(set(use.iloc[tr]['article.url']) & set(use.iloc[te]['article.url']))}")
except ImportError:
    print("  （未安装 scikit-learn，跳过；思路：按 article.url 分组划分）")

print("\n完成。下一步建议：抽样人工标注 200~300 条，量出 CAMEO 误报率，"
      "\n再决定用 article.kw_hits / relevance 做规则过滤，还是直接训练判别模型。")
