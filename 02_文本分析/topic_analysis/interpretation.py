"""Evidence-linked interpretation overlays; never rewrites clustering or human gold."""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from .common import ROOT, digest, read_json, read_jsonl, write_csv, write_json

LABELS = {
 'semantic_segments': [
  ('北美关税争端与贸易反制',False),('涉华人权、香港与相关制裁',True),
  ('中美及周边外交安全背景',True),('俄伊关联制裁、能源与规避',True),
  ('中澳商品贸易限制与缓和',False),('芯片、人工智能与技术出口限制',False)],
 'semantic_evidence': [
  ('关税加征与贸易反制',False),('涉华制裁与香港、新疆议题',True),
  ('芯片与技术出口限制',False),('中澳商品限制与关系缓和',False),
  ('俄罗斯关联制裁及规避',False),('伊朗石油贸易与关联制裁',False)],
 'semantic_bertopic': [
  ('中澳商品贸易限制与缓和',False),('涉新疆人权争议与相关限制',False),
  ('伊朗石油贸易与关联制裁',False),('中美及周边外交安全背景',True),
  ('美加关税争端与谈判',False),('香港相关制裁与政策调整',False),
  ('俄罗斯战争关联制裁',False),('英伟达与人工智能芯片出口',False),
  ('华为与半导体供应限制',False),('以巴相关定向制裁及盟友反应',False),
  ('涉墨毒品网络与定向制裁',False),('朝鲜半岛与日韩安全经贸背景',True),
  ('网络攻击关联定向制裁',False),('对台军售与军工企业反制',False),
  ('南海争议与实体限制',False),('委内瑞拉关联制裁与第三国企业',False),
  ('稀土出口、供应与限制预期',True),('涉巴导弹项目的中企定向制裁',False),
  ('军工关联实体与证券、出口限制',True)]
}

AUDIT = {
 'b3a25bd4ed62209b90b8d63069b734850bcf534eded671f18aa0ecb79700747c':
 ('农产品采购与香港政策的复合报道','mixed_topics','Chinese state-owned companies have suspended the purchases of American food',
  '存在农产品采购与香港政策两个议题；密度聚类拒分配不等于无关。保留为复合案例，不强制塞入单个主题。'),
 '6824254f49291c7d054064b9c7db1b0a9d057b80903c06060f14cdf245d8702f':
 ('伊朗人权定向制裁','outside_core7_context','The United States blacklisted several Iranian officials',
  '明确涉及制裁，但工具部分未说明；属于七国范围外背景，不能把它补进七国政策发生率。'),
 '911ee0a9193425891281122fb6f57edb0d3ec69dbee1b4568216585b52fa1d59':
 ('加拿大对以色列个人的交易限制','outside_core7_context','These measures will impose a prohibition on dealings',
  '与以巴议题有联系，但直接目标是个人；需保留实体范围，未知聚类结果不改为负例。'),
 '5fc47e6a96d797015c0f403adbc238681a2d2d548940cb6e67a1c10e833b5033':
 ('日本水产品进口限制与争端','underrepresented_issue','over China\'s ban on seafood from Japan',
  '提示十九主题仍未覆盖所有具体议题。保留为水产品限制补充案例；一次抽查不能证明全体缺少该主题。'),
 '5023cca3d6052b8a88c93692dad4d05c18a442b27c43bec42a379a022149b4ac':
 ('日本对俄出口和资产限制','multitool_event','Tokyo has applied an export ban',
  '短文同时包含出口限制和资产冻结，不能仅凭一个主主题丢掉另一措施；证据和动作表均保留。'),
 'e634676bb7bce0726b8ef20e5646e86a1f8e9baeea13cb866316f66ccd602638':
 ('人事新闻中的历史制裁','historical_background','In September 2018, the White House imposed sanctions',
  '正文主线是人事任命，制裁是2018年历史背景；不可解释为报道当期新增政策。')
}


def rows_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def name_topics(method, topics):
    labels = LABELS[method]
    # IDs are specific to this frozen run, not a reusable cross-model taxonomy.
    if len(topics) != len(labels) or sorted(t['topic'] for t in topics) != list(range(len(labels))):
        raise ValueError('Frozen topic structure changed: review labels again before applying them')
    result = []
    for topic in topics:
        label, mixed = labels[topic['topic']]
        result.append({**topic, 'label': label, 'algorithm_label': topic['label'],
                       'label_source': 'assistant_interpretation_not_human_gold', 'mixed_or_background': mixed,
                       'review_basis': 'keywords and selected source representatives; no external model API',
                       'boundary': 'Reading aid only; assignments unchanged. Geography must be checked at action/event level.'})
    return result


def audit_unknown(articles, assignments):
    by_id = {a['doc_id']: a for a in assignments}
    output = []
    for doc, (label, category, quote, note) in AUDIT.items():
        row = articles[doc]
        if by_id[doc]['topics']:
            raise ValueError('Audited article is no longer unassigned')
        start = row['text'].find(quote)
        if start < 0:
            raise ValueError('Audit quote not found in full source')
        output.append({'doc_id': doc, 'title': row['title'], 'suggested_reading_label': label,
                       'error_or_boundary': category, 'note': note, 'quote': quote,
                       'start': start, 'end': start+len(quote), 'available_date': row.get('available_date'),
                       'source': 'assistant_fulltext_development_audit', 'is_human_gold': False,
                       'original_topics': [], 'assignment_changed': False})
    return output


def localized_dyads(units, actions, articles, minimum=10):
    """Join country pairs through overlapping action evidence, not whole-article topics."""
    core = {'USA','CHN','JPN','KOR','AUS','CAN','MEX'}
    eligible = {}
    denominators = defaultdict(set)
    scopes = defaultdict(set)
    for action in actions:
        source, target = action.get('source_country'), action.get('target_country_code')
        if (action['doc_id'] in articles and action.get('graph_eligible')
                and source in core and target in core and source != target):
            dyad = source+'->'+target
            eligible[action['action_id']] = (dyad, action)
            denominators[dyad].add(action['doc_id'])
            scopes[dyad].add(action.get('target_scope','unspecified'))
    members, events = defaultdict(set), defaultdict(set)
    topics = sorted({u['topic'] for u in units if u['topic'] >= 0})
    for unit in units:
        if unit['topic'] < 0:
            continue
        for aid in unit['action_ids']:
            if aid in eligible:
                dyad, action = eligible[aid]
                key = (dyad, unit['topic'])
                members[key].add(unit['doc_id'])
                if action.get('event_id'):
                    events[key].add(action['event_id'])
    return [{'dyad':dyad,'topic':topic,'articles':len(members[(dyad,topic)]),
             'denominator_graph_linked_articles':len(docs),
             'share':len(members[(dyad,topic)])/len(docs) if len(docs)>=minimum else None,
             'distinct_linked_events':len(events[(dyad,topic)]),
             'target_scopes_in_denominator':sorted(scopes[dyad]),
             'boundary':'Eligible graph-action evidence overlap; multitheme membership, not policy incidence.'}
            for dyad,docs in sorted(denominators.items()) for topic in topics]


def build(output):
    output = Path(output)
    target = output/'interpretation'
    articles = {r['doc_id']: r for r in read_jsonl(output/'prepared/articles.jsonl')}
    named = {}
    frozen_sources = read_json(Path(__file__).with_name('interpretation_sources.json'))
    for method in LABELS:
        source = output/'experiments'/method/'topics.json'
        if digest(source.read_bytes()) != frozen_sources[method]:
            raise ValueError(f'Topic source changed for {method}; review names and update the frozen source fingerprints explicitly.')
        named[method] = name_topics(method, read_json(source))
        write_json(target/method/'topics_named.json', named[method])
        write_csv(target/method/'topic_dictionary.csv', [
            {'topic':t['topic'],'label':t['label'],'articles':t['n_articles'],
             'mixed_or_background':t['mixed_or_background'],'keywords':t['keywords'],
             'provenance':t['label_source']} for t in named[method]])
    unknown = audit_unknown(articles, read_jsonl(output/'experiments/semantic_bertopic/article_topics.jsonl'))
    write_json(target/'unassigned_development_audit.json', unknown)
    # Retain original policies and stage distinctions in auditable case files.
    actions = read_jsonl(output/'prepared/actions.jsonl')
    localized = {}
    for method in ['semantic_segments','semantic_evidence']:
        localized[method] = localized_dyads(read_jsonl(output/'experiments'/method/'units.jsonl'), actions, articles)
        write_csv(target/method/'evidence_linked_core7_topics.csv', localized[method])
    for case in unknown:
        case['original_actions'] = [a for a in actions if a['doc_id'] == case['doc_id']]
    write_json(target/'case_evidence.json', unknown)
    methods = []
    for status in read_json(output/'run_status.json'):
        method = status['experiment']
        metric = read_json(output/'experiments'/method/'metrics.json')
        stability = rows_csv(output/'experiments'/method/'stability.csv')
        seeds = [float(r['ARI_including_noise']) for r in stability if r['scenario']=='random_seed']
        methods.append({'method':method, 'topics':metric['topics'],
                        'assigned_articles':metric['assigned_articles'], 'articles':metric['articles'],
                        'seed_ARI_low':min(seeds) if seeds else None,'seed_ARI_high':max(seeds) if seeds else None,
                        'unit': 'article' if method in ['tfidf_document','semantic_document','semantic_bertopic'] else 'source_unit',
                        'boundary':'ARI is partition stability, not accuracy; granularities differ.'})
    write_csv(target/'method_comparison.csv', methods)
    lines = ['# 主题解释、问题处理与初步研究发现','',
      '本文为当前助手依据已生成表格和所读原文所作的开发性分析，未调用外部大模型。不是独立人工金标准，不报告人工准确率。',
      '', '## 已处理的问题','',
      '1. 为片段、证据窗口和BERTopic主题补充中文说明，另存解释层，不改写原始聚类标签或分配。',
      '2. 对宽泛外交背景、复合议题和条件性限制标注边界；不把所有主题报道计为新增政策。',
      '3. 全文复核6篇开发组未分配文章，记录原文位置、阅读标签和动作阶段。未分配仍保留未知，不批量强行归类。',
      '4. 阅读页面对近重复组去重，并减少代表文章与随机文章重叠。该修正改善阅读覆盖，不改变模型性能。',
      '5. 新增通过动作证据直接关联国家对的表，避免把一篇新闻的所有主题都解释为其中每个国家对的政策议题。原文章级表保留供对照。',
      '', '## 三种结果怎样配合使用','',
      '- 全文片段结果用于探索报道议题覆盖，允许一文多议题。',
      '- 证据窗口结果用于检查政策动作附近的议题，需同时报告12篇无证据文章。',
      '- BERTopic的19个主题提供较细议题，但242篇未知不能被忽略；其主题数量与固定6类的方法不同。',
      '- 未获得人工对照评分前，不宣布某一方法准确率最好。',
      '', '## 方法对照','', '|方法|主题数|覆盖文章|随机种子ARI范围|','|---|---:|---:|---:|']
    for r in methods:
        lines.append(f"|{r['method']}|{r['topics']}|{r['assigned_articles']}/{r['articles']}|{r['seed_ARI_low']:.3f}—{r['seed_ARI_high']:.3f}|")
    lines += ['', 'ARI衡量重新初始化后的分区一致性，不是事实正确率；文章和片段层的ARI不能直接排名。BERTopic的含噪声ARI还受到拒分配边界变化影响。',
              '', '## 初步研究发现：七国国家对的议题结构','']
    table = rows_csv(output/'experiments/semantic_segments/tables/dyads_core7.csv')
    groups = defaultdict(list)
    for r in table:
        if r['share'] and int(r['denominator_articles']) >= 30:
            groups[r['group']].append(r)
    for group, values in sorted(groups.items()):
        top = max(values, key=lambda r: float(r['share']))
        label = named['semantic_segments'][int(top['topic'])]['label']
        lines.append(f"- {group}：该组{top['denominator_articles']}篇文章中，{top['articles']}篇涉及“{label}”（{float(top['share']):.1%}）。")
    lines += ['', '以上国家对按正文动作关联，不表示每个片段本身都谈及该国家对；一文多个国家对/议题可同时计入。它反映样本报道结构，不是国家制裁总量或强度。',
              '', '### 更严格的动作证据关联视角','',
              '下列使用证据窗口主题，仅计入原交付中graph_eligible且双方在七国的动作，并要求单元与对应动作原文引文重叠。分母为该国家对有合格图动作的文章，不是上面全部相关报道；两种份额不能直接相减。']
    lines.append('国家对可能包含按实体所属国聚合的定向措施，并不代表对该国全面制裁；明细表保留target_scopes_in_denominator，原动作保留直接目标。')
    direct_groups = defaultdict(list)
    for r in localized['semantic_evidence']:
        if r['share'] is not None:
            direct_groups[r['dyad']].append(r)
    for group, values in sorted(direct_groups.items()):
        top = max(values,key=lambda r:r['share'])
        label = named['semantic_evidence'][top['topic']]['label']
        lines.append(f"- {group}：{top['articles']}/{top['denominator_graph_linked_articles']}篇合格图动作文章，其证据窗口涉及“{label}”（{top['share']:.1%}）。")
    lines += [
              '', '## 时间分布：需要回原文解释的高关注时段','']
    periods = rows_csv(output/'experiments/semantic_segments/tables/quarter.csv')
    for topic in named['semantic_segments']:
        valid = [r for r in periods if int(r['topic'])==topic['topic'] and r['share'] and int(r['denominator_articles'])>=30]
        if valid:
            peak = max(valid,key=lambda r:float(r['share']))
            lines.append(f"- “{topic['label']}”在合格季度中最高样本占比出现在{peak['group']}：{peak['articles']}/{peak['denominator_articles']}（{float(peak['share']):.1%}）。")
    lines += ['', '这里只筛选每季度至少30篇的样本组；最高占比不是真实政策发生高峰，也不构成历史因果结论。',
              '', '## 重复报道与来源敏感性','']
    sensitivity = rows_csv(output/'experiments/semantic_segments/tables/composition_sensitivity.csv')
    base = {r['topic']:float(r['share']) for r in sensitivity if r['scenario']=='all'}
    for scenario in ['one_report_per_near_group','without_largest_source']:
        selected = [r for r in sensitivity if r['scenario']==scenario and r['share']]
        delta = max(abs(float(r['share'])-base[r['topic']]) for r in selected)
        lines.append(f'- {scenario}：固定主题重新统计后，各主题文章份额的最大绝对变化为{delta*100:.2f}个百分点。')
    lines += ['', '固定主题份额变化小，不代表重新聚类结构不变。片段法去近重复后重新聚类ARI约0.654，说明结构仍需谨慎解释。',
              '', '## 未分配文章的全文复核案例','']
    for case in unknown:
        lines += [f"### {case['suggested_reading_label']}", '', f"文章ID：{case['doc_id']}", '',
                  f"> {case['quote']}", '', case['note'], '']
    lines += ['## 可以写入报告与尚不能声称的内容','',
              '可以报告：模型与数据版本、覆盖数量、多主题结构、样本内国家差异与时间分布、稳定性、原文支持的案例和失败边界。',
              '尚不能声称：独立人工准确率、新方法普遍优于基线、全体制裁发生率、预测风险已校准或新闻主题造成政策变化。',
              '', '后续正式盲评需要实际填写评分。本文的助手阅读标签不得回填为人工金标准。']
    (target/'分析报告初稿.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return target


if __name__ == '__main__':
    print(build(ROOT/'02_文本分析/分析结果/主题分析_全量'))
