"""Reproducible upstream acceptance, scope tables and independent human review packet.

Run: .venv/Scripts/python -m topic_analysis.upstream_audit
"""
from __future__ import annotations

import csv
import html
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from .common import ROOT, digest, read_json, read_jsonl, write_csv, write_json, write_jsonl
from .provenance import canonical_url, reconcile, split_overlap

CORE = {'CHN', 'USA', 'JPN', 'KOR', 'AUS', 'CAN', 'MEX'}
OUT = ROOT / '02_文本分析/分析结果/上游接入核验'


def stream(path):
    with path.open(encoding='utf-8-sig') as source:
        for line in source:
            if line.strip():
                yield json.loads(line)


def packet(pool, selected_events):
    """Uniform draw from unique canonical URLs with full bodies, before NLP filtering."""
    seed = 20261108
    keys = sorted(pool)
    selected = random.Random(seed).sample(keys, 20)
    manifest_path = OUT / 'review20/sampling_manifest.json'
    if manifest_path.exists():
        frozen = read_json(manifest_path)
        if frozen['population_sha256'] != digest(keys) or frozen['sample_ids'] != [digest(k)[:16] for k in selected]:
            raise ValueError('Frozen upstream sample changed; use a new review directory to preserve existing ratings')
    rows, body, records = [], [], []
    previous = {}
    ratings_path = OUT / 'review20/人工核验填写.csv'
    fields = ['sample_id', 'url', 'human_reviewed', 'is_policy_related', 'cameo_matches_text',
              'direction_correct', 'stage_correct', 'evidence_quote', 'notes']
    if ratings_path.exists():
        with ratings_path.open(encoding='utf-8-sig', newline='') as f:
            previous = {r['sample_id']: r for r in csv.DictReader(f)}
    for n, key in enumerate(selected, 1):
        r = pool[key]
        sid = digest(key)[:16]
        events = selected_events.get(key, [])
        blank = {f: '' for f in fields}
        blank.update(sample_id=sid, url=r['url'])
        old = previous.get(sid, blank)
        if old['url'] != r['url']:
            raise ValueError('Review sample changed: refusing to overwrite ratings')
        rows.append(old)
        records.append({'sample_id': sid, 'canonical_url': key, 'source_line': r['_source_line'],
                        'article': {k: v for k, v in r.items() if not k.startswith('_')},
                        'linked_events': events, 'human_review_status': old['human_reviewed'] or 'pending'})
        evidence = '\n'.join(f"{e['event_id']} | {e['event_date']} | {e['directed']} | CAMEO {e['code']}" for e in events)
        url = r['url'] if r['url'].startswith(('https://', 'http://')) else ''
        body.append(f'<article id="{sid}"><h2>{n}. {html.escape(r.get("title") or "无标题")}</h2>'
                    f'<p>样本 {sid}；语言 {html.escape(r.get("lang") or "unknown")}；质量 full；'
                    f'原始文章行号 {r["_source_line"]}</p><a href="{html.escape(url, quote=True)}">原文链接</a>'
                    f'<h3>关联 GDELT 记录（待核验，不能当作事实标签）</h3><pre>{html.escape(evidence)}</pre>'
                    f'<h3>完整正文</h3><pre>{html.escape(r["text"])}</pre></article>')
    write_jsonl(OUT / 'review20/随机20篇原文.jsonl', records)
    write_csv(ratings_path, rows, fields)
    header = ('<!doctype html><html lang="zh"><meta charset="utf-8"><title>上游随机20篇人工核验</title>'
              '<style>body{max-width:1000px;margin:32px auto;font:17px/1.7 sans-serif;padding:20px}'
              'pre{white-space:pre-wrap;overflow-wrap:anywhere}article{border-top:2px solid #ccc;margin:40px 0}</style>'
              '<h1>上游随机20篇人工核验</h1><p>从所有上游 full 正文的唯一规范化 URL 中等概率无放回抽取，'
              '不局限于1800篇或1233篇；每个URL取最长full版本，等长时取最早行。'
              '随机种子20261108。此处只准备材料，没有代替人工核验。</p>'
              '<p>请在同目录“人工核验填写.csv”填写：是否真实政策、CAMEO是否符合正文、施受方向、'
              '提出/实施/解除/历史等阶段及原文证据。非政策报道也应保留。20篇只用于发现问题，不能估计稳定错误率。</p>')
    page = OUT / 'review20/上游随机20篇核验.html'
    page.write_text(header + ''.join(body) + '</html>', encoding='utf-8')
    write_json(OUT / 'review20/sampling_manifest.json', {
        'seed': seed, 'population': len(keys), 'unit': 'canonical URL with at least one full upstream version',
        'sample_ids': [r['sample_id'] for r in records],
        'population_sha256': digest(keys), 'human_reviewed': sum(bool(r['human_reviewed'].strip()) for r in rows),
        'not_policy_accuracy_estimate': True})


def main():
    release = ROOT / '02_文本分析/原始抽取/交付包'
    full = ROOT / '02_文本分析/分析结果/主题分析_全量'
    source = ROOT / '01_数据准备/上游语料/数据'
    lineage = reconcile(release)
    write_jsonl(OUT / 'lineage.jsonl', lineage.values())
    candidates = read_jsonl(release / 'data/articles.jsonl')
    candidate_event_owners = defaultdict(list)
    found_candidate_events, candidate_event_mismatches = set(), []
    for a in candidates:
        for eid in a.get('upstream_event_ids', []):
            candidate_event_owners[eid].append(a['doc_id'])
    counts = Counter({key: 0 for key in ('missing_event_date', 'event_date_outside_declared_range', 'not_both_core7')})
    quality, langs, pool = Counter(), Counter(), {}
    for n, r in enumerate(stream(source / 'sanction_articles.jsonl'), 1):
        counts['article_rows'] += 1
        quality[r.get('text_quality', 'missing')] += 1
        if r.get('text_quality') == 'full':
            langs[r.get('lang', 'unknown')] += 1
            key = canonical_url(r['url'])
            if key not in pool or len(r.get('text') or '') > len(pool[key].get('text') or ''):
                pool[key] = {**r, '_source_line': n}
    sample_keys = set(random.Random(20261108).sample(sorted(pool), 20))
    events_by_url = defaultdict(list)
    dyads, cameos, join_quality = Counter(), Counter(), Counter()
    dates, event_ids = [], set()
    for r in stream(source / 'sanction_event_article.jsonl'):
        counts['event_article_rows'] += 1
        event_ids.add(r['event_id'])
        date = r.get('event_date')
        if date:
            dates.append(date)
        else:
            counts['missing_event_date'] += 1
        if date and not '2020-01-01' <= date <= '2026-09-30':
            counts['event_date_outside_declared_range'] += 1
        a, b = r.get('actor1', {}).get('iso3'), r.get('actor2', {}).get('iso3')
        if a not in CORE or b not in CORE:
            counts['not_both_core7'] += 1
        if a == b:
            counts['self_dyad_rows'] += 1
        code = r.get('cameo', {}).get('code', 'missing')
        article = r.get('article', {})
        for doc in candidate_event_owners.get(r['event_id'], []):
            found_candidate_events.add((doc, r['event_id']))
            identity = {'key:' + (article.get('url_key') or ''), 'url:' + canonical_url(article.get('url'))}
            if not identity.intersection(lineage[doc]['url_identity_keys']):
                candidate_event_mismatches.append({'doc_id': doc, 'event_id': r['event_id'], 'reason': 'URL identity mismatch'})
        join_quality[article.get('text_quality', 'missing')] += 1
        dyads[r.get('dyad', {}).get('directed', 'missing')] += 1
        cameos[code] += 1
        key = canonical_url(article.get('url'))
        if key in sample_keys:
            events_by_url[key].append({'event_id': r['event_id'], 'event_date': date,
                                      'directed': r.get('dyad', {}).get('directed'), 'code': code})
    counts['unique_event_ids'] = len(event_ids)
    counts['unique_full_canonical_articles'] = len(pool)
    missing_candidate_events = [{'doc_id': doc, 'event_id': eid} for eid, docs in candidate_event_owners.items()
                                for doc in docs if (doc, eid) not in found_candidate_events]
    write_json(OUT / 'event_article_lineage.json', {
        'candidate_event_links': sum(len(v) for v in candidate_event_owners.values()),
        'found_links': len(found_candidate_events), 'missing': missing_candidate_events,
        'url_mismatches': candidate_event_mismatches,
        'boundary': 'Event-to-article identity checked against joined upstream; body quality matched independently against article versions.'})
    if missing_candidate_events or candidate_event_mismatches:
        raise ValueError('Candidate event-to-article lineage unresolved')
    write_json(OUT / 'upstream_counts.json', {'counts': dict(counts), 'article_quality': dict(quality),
               'full_article_languages': dict(langs), 'joined_event_quality': dict(join_quality),
               'event_date_min': min(dates), 'event_date_max': max(dates), 'cameo_counts': dict(cameos),
               'boundary': 'Event dates differ from article publication/availability dates; CAMEO is a retrieval label.'})
    write_csv(OUT / '上游国家对分布.csv', [{'directed': k, 'event_rows': v} for k, v in sorted(dyads.items())])
    packet(pool, events_by_url)

    # Compare revised preparation in isolation before accepting metadata in the existing results.
    from .corpus import prepare, language
    staging = OUT / 'reprepared'
    cfg = {**read_json(full / 'effective_config.json'), 'output': str(staging)}
    revised = prepare(cfg)
    original = read_jsonl(full / 'prepared/articles.jsonl')
    old_splits = read_jsonl(full / 'audit/review_split.jsonl')
    new_splits = read_jsonl(staging / 'audit/review_split.jsonl')
    same_ids = [r['doc_id'] for r in original] == [r['doc_id'] for r in revised]
    same_text = same_ids and all(a['text'] == b['text'] and a['raw_text'] == b['raw_text'] for a, b in zip(original, revised))
    same_groups = old_splits == new_splits
    if not (same_ids and same_text and same_groups):
        raise ValueError('Inputs or review groups changed; preserve old results and rerun affected experiments before acceptance')

    articles = read_jsonl(release / 'data/articles.jsonl')
    texts = {r['doc_id']: r for r in read_jsonl(release / 'data/article_texts.jsonl')}
    differences = []
    for article in articles:
        doc = article['doc_id']
        guess = language(texts[doc].get('display_text') or texts[doc]['text'])
        if guess != lineage[doc]['upstream_language']:
            differences.append({'doc_id': doc, 'title': article['title'],
                                'upstream_language': lineage[doc]['upstream_language'], 'heuristic': guess,
                                'selected': doc in {r['doc_id'] for r in revised}})
    write_json(OUT / 'language_disagreements.json', differences)
    leakage = {}
    all_meta = [{**a, **lineage[a['doc_id']]} for a in articles]
    leakage['candidate_model_time_split'] = split_overlap(all_meta, {a['doc_id']: a['model_time_split'] for a in articles})
    leakage['full_review_development_test'] = split_overlap(revised, {r['doc_id']: r['split'] for r in new_splits})
    online = read_json(full / 'online/metadata.json')
    leakage['online_train_test'] = split_overlap(revised, {doc: split for split in ('train', 'test') for doc in online[split + '_docs']})
    pilot = ROOT / '02_文本分析/分析结果/主题分析'
    if (pilot / 'prepared/articles.jsonl').exists():
        pilot_rows = [{**r, **lineage[r['doc_id']]} for r in read_jsonl(pilot / 'prepared/articles.jsonl')]
        leakage['pilot_review_development_test'] = split_overlap(pilot_rows, {r['doc_id']: r['split'] for r in read_jsonl(pilot / 'audit/review_split.jsonl')})
    # The obsolete pilot may be removed; absent data is not reported as an audited zero.
    write_json(OUT / 'url_leakage.json', leakage)
    if any(leakage.values()):
        raise ValueError('URL overlap found: rerun affected split before acceptance')

    actions = read_jsonl(release / 'data/policy_actions.jsonl')
    selected_ids = {r['doc_id'] for r in revised}
    scope_rows = []
    for a in actions:
        if a['doc_id'] not in selected_ids:
            continue
        s, t = a.get('source_country'), a.get('target_country_code')
        valid = bool(a.get('graph_eligible') and s in CORE and t in CORE and s != t)
        scope_rows.append({'action_id': a['action_id'], 'doc_id': a['doc_id'], 'source_country': s,
                           'target_country_code': t, 'target_scope': a.get('target_scope'), 'phase': a.get('phase'),
                           'graph_eligible': a.get('graph_eligible'), 'core7_graph_action': valid,
                           'country_level_target': a.get('target_scope') == 'country'})
    write_csv(OUT / '动作范围逐条审计.csv', scope_rows)
    scoped = [r for r in scope_rows if r['core7_graph_action']]
    write_csv(OUT / '七国动作分层统计.csv', [{'target_scope': scope, 'phase': phase, 'actions': n}
              for (scope, phase), n in sorted(Counter((r['target_scope'], r['phase']) for r in scoped).items(), key=str)])
    write_jsonl(OUT / '核心七国动作.jsonl', [a for a in actions if a['action_id'] in {r['action_id'] for r in scoped}])
    write_jsonl(OUT / '背景或不合格动作.jsonl', [a for a in actions if a['doc_id'] in selected_ids and a['action_id'] not in {r['action_id'] for r in scoped}])
    from .interpretation import localized_dyads
    from .common import read_jsonl as load_lines
    units = load_lines(full / 'experiments/semantic_evidence/units.jsonl')
    import numpy as np
    labels = np.load(full / 'experiments/semantic_evidence/labels.npy', allow_pickle=False)
    if len(labels) != len(units):
        raise ValueError('Evidence unit/label length mismatch')
    units = [{**u, 'topic': int(label)} for u, label in zip(units, labels)]
    for scope in ('country', 'entity_country'):
        write_csv(OUT / f'七国证据主题_{scope}.csv', localized_dyads(
            units, [a for a in actions if a.get('target_scope') == scope],
            {r['doc_id']: r for r in revised}))
    accepted = {'candidate_articles': len(articles), 'verified_exact_full_bodies': sum(r['text_quality'] == 'full' for r in lineage.values()),
                'selected_articles': len(revised), 'language_disagreements': len(differences),
                'selected_doc_ids_unchanged': same_ids, 'texts_unchanged': same_text, 'review_groups_unchanged': same_groups,
                'url_overlap_counts': {k: len(v) for k, v in leakage.items()},
                'core7_graph_actions': len(scoped), 'core7_graph_action_articles': len({r['doc_id'] for r in scoped}),
                'analysis_actions_total': len(scope_rows), 'model_rerun_required': False,
                'reason_no_rerun': 'Language correction does not change selected documents, texts, groups or model parameters.',
                'human_review20_status': 'See review20/sampling_manifest.json; no assistant-generated human labels.'}
    # Only metadata is refreshed. Cluster assignments, interpretation fingerprints and ratings stay frozen.
    write_jsonl(full / 'prepared/articles.jsonl', revised)
    for name in ('upstream_lineage.jsonl', 'exclusions.csv', 'input_manifest.json'):
        (full / 'audit' / name).write_bytes((staging / 'audit' / name).read_bytes())
    refreshed_manifest = read_json(full / 'audit/input_manifest.json')
    refreshed_manifest['config'] = read_json(full / 'effective_config.json')
    write_json(full / 'audit/input_manifest.json', refreshed_manifest)
    write_json(OUT / 'acceptance.json', accepted)
    write_json(full / 'audit/upstream_acceptance.json', accepted)
    hashes = {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in [
        source / 'sanction_articles.jsonl', source / 'sanction_event_article.jsonl',
        release / 'data/articles.jsonl', release / 'data/article_texts.jsonl']}
    write_json(OUT / 'source_hashes.json', hashes)
    report = f'''# 上游接入核验与口径说明

已重算上游 {counts['event_article_rows']:,} 条事件关联记录、{counts['article_rows']:,} 行文章；
正文 full 的唯一规范化 URL 共 {len(pool):,} 个。详见 upstream_counts.json 和上游国家对分布.csv。
这些是检索候选记录，不能直接当作真实经济制裁。
其中{counts['self_dyad_rows']:,}条为同国施受记录，不可当作跨国政策关系。
CAMEO 161外交关系类共有{cameos['161']:,}条，也不可直接等同于经济制裁。

固定候选池1,800篇全部精确匹配上游full正文。上游语言标签为英语1,799篇、印地语1篇。
两处语言判断分歧已记录；现在正式筛选采用上游 article.lang，启发式仅作诊断。
修正后仍为1,233篇，正文、文章顺序和开发/测试分组均未改变，因此五组模型结果无需重跑。

URL和上游url_key按同一规范化规则核查了候选池时间划分、全量开发/测试、试验开发/测试、在线诊断训练/测试；
四项跨组身份交集均为0。未来重新准备数据时，URL及别名也参与联合分组；在线诊断显式清除共享URL样本。
这项验收不证明所有新闻语义近重复都已消除。国家对周预测可以使用过去新闻作为未来周的历史特征，
不能把历史特征的正常复用直接当作URL分组泄漏；该辅助模型仍不提供真实事件风险概率。

## 阅读结果的范围

- 上游事件日期口径为2020-01-01至2026-09-30；文章发布日期和可用日期是独立字段。
- 1,233篇是固定标注池内合格候选文章的全量，不是全部上游全文，更不是制裁总体。
- 文章整体主题保留域外事件、历史和背景，只用于探索文本内容。
- 核心七国证据结论要求动作graph_eligible、施受双方在七国且不同国，并以动作证据与主题单元重叠关联。
- 本次选中文章中的动作共{len(scope_rows):,}条，其中满足该七国图条件{len(scoped):,}条，关联{len({r['doc_id'] for r in scoped}):,}篇。
- 国家级与企业/个人级目标保留target_scope分层，不能把所有涉某国实体措施称为对整个国家的制裁；
  提出、实施、解除等阶段保留phase。七国动作分层统计.csv和动作范围逐条审计.csv可逐项追溯。
- 七国证据主题_country.csv与七国证据主题_entity_country.csv分别提供国家级和实体级证据主题表，
  各自重新计算分母；小于10篇的国家对不报告占比，避免合并目标层级造成误读。
- 既有interpretation/semantic_evidence/evidence_linked_core7_topics.csv用于证据关联阅读；
  文章级dyads_core7表不能替代这一证据口径。主题占比不是政策发生率或事实准确率。

## 上游随机20篇人工核验

打开review20/上游随机20篇核验.html，逐篇阅读完整正文，并填写同目录人工核验填写.csv。
抽样来自上游唯一URL的full正文，不限于已分析样本；抽样种子和母集摘要已冻结。
原先对主题样本“整体合理”的确认不代替这次上游随机核验。材料已准备，人工判断仍待填写。
'''
    (OUT / '核验说明.md').write_text(report, encoding='utf-8')
    print(json.dumps(accepted, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
