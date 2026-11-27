"""Readable development-only review materials, with fixed random sampling."""
from __future__ import annotations

import html
import random
from pathlib import Path

from .common import ROOT, digest, read_json, read_jsonl


def escape(value):
    return html.escape(str(value))


def diverse_documents(candidates, articles, limit, excluded=()):
    """Prefer different near-duplicate groups; never pad with repeat reports."""
    excluded = set(excluded)
    groups = {articles[d].get('near_group', d) for d in excluded}
    selected = []
    for doc in candidates:
        group = articles[doc].get('near_group', doc)
        if doc not in excluded and group not in groups:
            selected.append(doc)
            groups.add(group)
            excluded.add(doc)
        if len(selected) >= limit:
            break
    return selected


def build(output):
    output = Path(output)
    articles = {r['doc_id']: r for r in read_jsonl(output/'prepared/articles.jsonl')}
    splits = {r['doc_id']: r['split'] for r in read_jsonl(output/'audit/review_split.jsonl')}
    development = {d for d in articles if splits[d] == 'development'}
    parts = ["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>主题核验材料 · 开发组</title><style>
body{font:16px/1.8 system-ui,sans-serif;max-width:1100px;margin:32px auto;padding:0 22px;color:#243047}
h1,h2,h3{line-height:1.4}section{border:1px solid #d6deea;border-radius:10px;padding:20px;margin:20px 0}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:15px/1.8 system-ui,sans-serif;background:#f5f7fa;padding:16px}
summary{cursor:pointer;font-weight:600}small{color:#526174}blockquote{border-left:4px solid #5286bc;padding-left:16px}
a{color:#175cac}nav a{display:inline-block;margin:6px 16px 6px 0}table{border-collapse:collapse}td,th{border:1px solid #ccd5df;padding:8px}
</style><h1>主题核验材料 · 开发组</h1>
<p>此页仅展示开发组文章，测试组留待最终评价。主题名为自动关键词，尚未人工确认。
每个主题随机抽取最多5篇文章；固定种子可复现，优先不同近重复组，并避开已展示代表文章。
如显示中文阅读标签，其来源为助手解释，尚不是人工金标准；原始聚类分配不变。</p>
<table><tr><th>检查项目</th><th>阅读时记录什么</th></tr>
<tr><td>混合主题</td><td>该组文章是否围绕同一问题？能否明确命名？是否需要拆分？</td></tr>
<tr><td>遗漏</td><td>展开全文，查看文章的重要议题是否未出现在已分配主题中。</td></tr>
<tr><td>上下文丢失</td><td>对照片段和全文，检查否定、历史背景、条件、施加方和目标是否被误读。</td></tr>
<tr><td>记录方式</td><td>记下实验、主题号、文章ID、原文依据、错误类型和建议；本页没有自动保存填写功能。</td></tr></table><nav>"""]
    statuses = [s for s in read_json(output/'run_status.json') if s['status'] == 'complete']
    for status in statuses:
        name = status['experiment']
        parts.append(f'<a href="#{escape(name)}">{escape(name)}</a>')
    parts.append('</nav>')

    def article(doc, topics):
        row = articles[doc]
        return (f'<details><summary>{escape(row["title"])}</summary>'
                f'<small>文章ID：{escape(doc)}<br>本方法分配主题：{escape(topics)}；'
                f'可用日期：{escape(row.get("available_date"))}</small>'
                f'<pre>{escape(row["text"])}</pre></details>')

    for status in statuses:
        name = status['experiment']
        folder = output/'experiments'/name
        topics = read_json(folder/'topics.json')
        named = output/'interpretation'/name/'topics_named.json'
        if named.exists():
            topics = read_json(named)
        assignments = {r['doc_id']: r for r in read_jsonl(folder/'article_topics.jsonl')}
        parts.append(f'<h2 id="{escape(name)}">{escape(name)}</h2>')
        for topic in topics:
            tid = topic['topic']
            parts.append(f'<section><h3>主题 {tid}：{escape(topic["label"])}</h3>'
                         f'<p><b>关键词：</b>{escape("、".join(topic["keywords"]))}</p>'
                         '<h4>代表片段：对照所属文章全文检查上下文</h4>')
            if topic.get('mixed_or_background'):
                parts.append('<p><b>复核提示：</b>该主题可能混合背景或多个议题，不能把所有相关报道计为新增经济措施。</p>')
            reps = [r for r in topic['representatives'] if r['doc_id'] in development]
            chosen = diverse_documents([r['doc_id'] for r in reps], articles, 6)
            by_doc = {r['doc_id']: r for r in reps}
            reps = [by_doc[d] for d in chosen]
            if not reps:
                parts.append('<p>原有代表片段均不在开发组，此处不展示测试组材料；请阅读下方开发组随机文章。</p>')
            for rep in reps:
                parts.append(f'<blockquote>{escape(rep["text"])}</blockquote>'
                             f'<small>原文字符位置 [{rep["start"]}, {rep["end"]})</small>')
                parts.append(article(rep['doc_id'], assignments[rep['doc_id']]['topics']))
            candidates = sorted(d for d in development if tid in assignments[d]['topics'])
            random.Random(int(digest([20261106, name, tid])[:12], 16)).shuffle(candidates)
            parts.append(f'<h4>开发组随机文章（该主题共{len(candidates)}篇，展示最多5篇）</h4>')
            for doc in diverse_documents(candidates, articles, 5, excluded=chosen):
                parts.append(article(doc, assignments[doc]['topics']))
            parts.append('</section>')
        unknown = sorted(d for d in development if not assignments[d]['topics'])
        if unknown:
            parts.append('<section><h3>未分配或无证据单元：检查是否漏掉重要议题</h3>')
            for doc in unknown[:8]:
                parts.append(article(doc, []))
            parts.append('</section>')
    parts.append('</html>')
    target = output/'review/开发组主题核验.html'
    target.write_text(''.join(parts), encoding='utf-8')
    print(target)


if __name__ == '__main__':
    build(ROOT/'02_文本分析/分析结果/主题分析')
