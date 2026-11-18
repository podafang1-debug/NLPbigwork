"""Assemble a bounded research report with traceable statistics and audit cases."""
from __future__ import annotations

import html
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from .common import ROOT, digest, read_json, read_jsonl, write_csv, write_json
from .interpretation import AUDIT, rows_csv

REVIEWS = [
 ('historical_background','In September 2018, the United States imposed sanctions',
  '主线为2023年人事任命，制裁是2018年背景，不能计为当期新增政策。'),
 ('attribution_scope','they welcomed the sanctions imposed on Chinese officials by other Western nations',
  '澳新表达支持，实施主体在后文列为美欧英加；不可把欢迎制裁解释为澳新自行实施。'),
 ('outside_core_scope','banning them from entering Estonia',
  '主体和目标均在七国之外，且明确措施为入境禁令；属于样本背景，不进入七国经济政策核心结论。'),
 ('consequence_analysis','the market is also concerned about the impact of the copper industry',
  '主要分析铜市场、融资和物流后果；预测和影响判断不是新政策记录，不能把银行自主行为直接归为国家制裁。'),
 ('mixed_digest_unspecified_tool','did not spell out what form the sanctions would take',
  '市场简报含军售制裁信号，但工具未说明；不能臆造资产冻结。简报其他段落会稀释整篇主题。'),
 ('concrete_policy_rejected_by_density','a prohibition on the export to Russia of designated goods',
  '存在加拿大对俄出口限制的明确报道。密度聚类拒分配不等于文本无关，也不代表19个主题已覆盖所有文章。'),
 ('opinion_dilution','In March, the Trump administration announced sanctions against officials in Hong Kong',
  '文章主线为媒体倾向评论，只有部分段落提及香港制裁；适合用证据片段补充阅读，不依据评论推断真实政策效果。'),
 ('proposal_not_implemented','Multiple scenarios could play out in the next few weeks and months',
  'DOE对非FTA出口许可审查的暂停与对华全面禁售设想不同；作者列举多种未来情景，不能当成全面禁令已生效。'),
 ('mixed_news_brief','it joined the Western nations in sanctioning four high-ranking officials',
  '综合简报包含明确制裁提及及大量无关政治新闻；需要分段，同时区分官员定向措施和针对整个国家的限制。')
]


def expanded_audit(output):
    output = Path(output)
    selected = read_json(output/'interpretation/expanded_audit_selection.json')
    if len(selected['selected']) != len(REVIEWS):
        raise ValueError('Audit quota changed; review the selected full texts again')
    articles = {r['doc_id']:r for r in read_jsonl(output/'prepared/articles.jsonl')}
    splits = {r['doc_id']:r['split'] for r in read_jsonl(output/'audit/review_split.jsonl')}
    unknown = {r['doc_id'] for r in read_jsonl(output/'experiments/semantic_bertopic/article_topics.jsonl') if not r['topics']}
    result = []
    for selection,(category,quote,note) in zip(selected['selected'],REVIEWS):
        doc = selection['doc_id']; row = articles[doc]
        if doc not in unknown or splits[doc] != 'development' or doc in AUDIT:
            raise ValueError('Expanded audit must use new development-only unassigned articles')
        start = row['text'].find(quote)
        if start < 0:
            raise ValueError(f'Audit quote missing: {doc}')
        result.append({**selection,'title':row['title'],'category':category,'note':note,
                       'quote':quote,'start':start,'end':start+len(quote),
                       'source':'assistant_fulltext_review','is_human_gold':False,
                       'assignment_changed':False,'source_text_sha256':digest(row['text'])})
    write_json(output/'interpretation/expanded_unknown_audit.json',result)
    return result


def figure_coverage(metrics, target):
    fig,ax=plt.subplots(figsize=(9,4))
    labels=['TF-IDF','Semantic document','Semantic segments','Evidence windows','BERTopic']
    ax.barh(labels,[m['assigned_articles']/m['articles'] for m in metrics],color='#437ca7')
    ax.set(xlim=(0,1.08),xlabel='Assigned article fraction (coverage, not accuracy)',title='Coverage on the same 1,233 articles')
    for i,m in enumerate(metrics):
        ax.text(m['assigned_articles']/m['articles']+.01,i,f"{m['assigned_articles']}/{m['articles']}",va='center',fontsize=9)
    fig.tight_layout();fig.savefig(target,dpi=160);plt.close(fig)


def build(output):
    output=Path(output); target=output/'research_report';target.mkdir(exist_ok=True)
    before={s['experiment']:digest((output/'experiments'/s['experiment']/'article_topics.jsonl').read_bytes())
            for s in read_json(output/'run_status.json')}
    audits=expanded_audit(output)
    methods=list(before)
    metrics=[read_json(output/'experiments'/m/'metrics.json') for m in methods]
    figure_coverage(metrics,target/'coverage.png')
    strict=rows_csv(output/'interpretation/semantic_evidence/evidence_linked_core7_topics.csv')
    lookup={(r['dyad'],int(r['topic'])):r for r in strict}
    actions=read_jsonl(output/'prepared/actions.jsonl')
    by_action={a['action_id']:a for a in actions}
    articles={r['doc_id']:r for r in read_jsonl(output/'prepared/articles.jsonl')}
    units=read_jsonl(output/'experiments/semantic_evidence/units.jsonl')
    # Statistics remain traceable to the same evidence-overlap eligibility as the strict table.
    specs=[('F1','北美贸易争端中的关税议题','USA->CAN',0),
           ('F2','中澳限制与缓和议题','CHN->AUS',3),
           ('F3','对华技术限制议题','USA->CHN',2)]
    evidence=[]
    for fid,title,dyad,topic in specs:
        for unit in units:
            if unit['topic']!=topic:continue
            candidates=[]
            for aid in unit['action_ids']:
                a=by_action[aid]
                if a.get('graph_eligible') and a.get('source_country')+'->'+a.get('target_country_code','')==dyad:
                    candidates.append(a)
            if not candidates:continue
            a=candidates[0];row=articles[a['doc_id']]
            q=next(q for q in a['action']['evidence'] if q['start']<unit['end'] and q['end']>unit['start'])
            if row['raw_text'][q['start']:q['end']]!=q['quote']:raise ValueError('Case source span mismatch')
            evidence.append({'finding_id':fid,'title':title,'dyad':dyad,'topic':topic,
                             'statistic':lookup[(dyad,topic)],'doc_id':a['doc_id'],
                             'article_title':row['title'],'source_url':row['source_url'],
                             'action_id':a['action_id'],'event_id':a.get('event_id'),
                             'phase':a['phase'],'target_scope':a['target_scope'],
                             'quote':q['quote'],'start':q['start'],'end':q['end'],
                             'source_basis':'raw_text Unicode source span; contextual evidence, not population validation'})
            break
    if len(evidence)!=3:raise ValueError('Missing finding evidence')
    write_json(target/'findings_evidence.json',evidence)
    from .verification import build as verify_official_cases
    official={r['finding_id']:r for r in verify_official_cases(output)}
    for e in evidence:
        e['official_verification']=official[e['finding_id']]
    write_json(target/'findings_evidence.json',evidence)
    write_csv(target/'findings_table.csv',[{'finding':e['finding_id'],'dyad':e['dyad'],
              'topic':e['topic'],'articles':e['statistic']['articles'],
              'denominator':e['statistic']['denominator_graph_linked_articles'],
              'share':e['statistic']['share'],'doc_id':e['doc_id'],'action_id':e['action_id']}
              for e in evidence])
    fig,ax=plt.subplots(figsize=(8,4))
    ax.bar([e['finding_id'] for e in evidence],[float(e['statistic']['share']) for e in evidence],color='#3e8c82')
    ax.set(ylim=(0,1.12),ylabel='Article membership share',title='Evidence-linked policy topics (different dyad denominators)')
    for i,e in enumerate(evidence):
        r=e['statistic'];ax.text(i,float(r['share'])+.025,f"{r['articles']}/{r['denominator_graph_linked_articles']}",ha='center')
    fig.tight_layout();fig.savefig(target/'evidence_findings.png',dpi=160);plt.close(fig)
    lines=['# 经济制裁候选新闻的主题结构与证据关联分析','',
      '## 摘要','',
      '本研究对1,233篇合格候选新闻开展五组主题分析。全文片段用于议题覆盖，政策证据窗口用于解释动作附近的议题，BERTopic用于补充细分主题。研究重点是样本内的议题结构与方法边界，不预测制裁发生概率。',
      '', '## 研究问题与分析主线','',
      '1. 语义表示与词频表示的分区稳定性和覆盖有何不同？',
      '2. 从整篇到片段、再到证据窗口，议题覆盖与政策聚焦之间有什么差异？',
      '3. 在七国范围内，动作证据支持哪些国家对议题差异？',
      '', '主线：全文片段用于探索背景与多议题；核心政策结论采用证据窗口与合格动作的直接关联；BERTopic仅提供细分和未知案例。没有依据内部指标宣布统一优胜方法。',
      '', '## 数据、方法与复现','',
      '上游固定标注池为1,800篇。按正文、语言、研究范围、日期及精确去重筛得1,233篇。'
      + ('接入复核已逐篇验证1,800篇均精确匹配上游full正文；语言筛选现采用上游article.lang，原启发式仅作诊断。两处语言分歧修正后入选文章、正文和开发/测试分组未变，因此保留既有模型结果。URL和别名在候选时间划分、开发/测试、在线训练/测试中均无交集。'
         if (output/'audit/upstream_acceptance.json').exists() else '本次准备阶段采用英语启发式筛选。')
      + '样本并非总体随机观测面板。模型为Qwen3 Embedding 0.6B，实际版本、配置和软件环境见上一级audit目录。语义推理在本机RTX 4060离线完成，没有调用外部大模型。',
      '五组方法包括TF-IDF整篇、语义整篇、语义全文片段、语义证据窗口和语义BERTopic。K-Means分支固定6类，BERTopic自动形成19类，粒度不同。自动测试与全量完整性验收通过；这些检查不等于事实正确率。',
      '', '## 方法结果与选择依据','',
      '![文章覆盖](coverage.png)','',
      '整篇及全文片段覆盖1,233篇；证据窗口覆盖1,221篇，12篇无证据单元；BERTopic覆盖991篇，242篇未分配。覆盖高不代表归类准确。不同粒度的ARI不直接排名。',
      '在相同文章粒度下，语义整篇的随机种子ARI为0.888—0.895，传统基线为0.420—0.542。这支持“在本次配置下分区更稳定”，不支持“事实准确率更高”。',
      '', '## 背景主题的处理规则','',
      '外交安全背景、复合涉华议题、俄伊能源背景、半岛新闻、稀土限制预期等均保留阅读标签，不直接计为新增政策。只有主题与合格图动作证据重叠、国家对在七国且不同国时，才进入核心证据关联表。历史、否定、条件和实体范围沿用原动作记录，不因主题命名改写。',
      '补充接入审计见“02_文本分析/分析结果/上游接入核验”：1,233篇中共有2,822条动作，满足七国、非同国及图资格条件的398条关联280篇。其中国家级目标217条、实体所属国目标181条，另按阶段分别统计。国家级与实体级证据主题表各自计算分母；下文三项发现使用含两类目标的合格动作文章口径，不能概括为针对整个国家的制裁。'
      if (output/'audit/upstream_acceptance.json').exists() else '',
      '', '## 三项有证据支持的样本发现','',
      '![动作证据关联](evidence_findings.png)','',
      '图中各项分母为相应国家对有合格图动作的文章数，彼此不同；同一文章可能有多个主题和动作。', '']
    for e in evidence:
        r=e['statistic'];lines += [f"### {e['finding_id']}：{e['title']}", '',
          f"{e['dyad']}的{r['denominator_graph_linked_articles']}篇合格图动作文章中，{r['articles']}篇的相关证据窗口落入该主题（{float(r['share']):.1%}）。这只描述当前样本中的证据关联。", '',
          f"代表报道：{e['article_title']}。动作阶段：{e['phase']}；目标范围：{e['target_scope']}。", '',
          f"> {e['quote']}", '', f"[新闻来源]({e['source_url']})；文章ID：{e['doc_id']}；动作ID：{e['action_id']}。", '']
        lines += [{'F1':'该主题包含关税和其他贸易反制，并非每个动作都属于加征关税。',
                   'F2':'该例为缓和措施，且直接对象涉及企业；不能称为新增或升级制裁。',
                   'F3':'该例仅为考虑中的准备信号，不表示新限制已生效。'}[e['finding_id']],
                  '原文引文用于定位媒体报道，以下另列官方来源核对的具体范围。','']
        verification=official[e['finding_id']]
        lines += ['**官方核验：**'+verification['report_wording'],'',
                  f"[官方材料：{verification['source_title']}]({verification['source_url']})。官方发布日期：{verification['source_published_date']}。",'',
                  '尚未确认：'+'；'.join(verification['unverified_parts'])+'。','']
    lines += ['## 稳健性与时间分析','',
      '固定片段主题后，按近重复组保留一篇时最大主题份额变化约0.74个百分点；去最大来源后约0.39个百分点。但重新聚类的片段去重复ARI约0.654，因此份额稳定与结构稳定不能混为一谈。',
      '季度图只使用日期合格文章；样本份额峰值不是真实制裁发生峰值，不能据此推断政策因果。详细季度表和趋势图见上一级experiments/semantic_segments/tables与figures。',
      '', '## 未分配文章的扩大抽查','',
      f"在已有6篇全文复核外，新增{len(audits)}篇开发组文章，覆盖2020—2025年、9个来源及短中长三档。抽样为探索性配额抽样，不是按总体概率抽样，不估计242篇的错误率。全部核验由当前助手阅读全文完成，不是人工金标准。", '']
    for r in audits:
        lines += [f"### {r['title']}", '',f"年份：{r['year']}；长度：{r['chars']}；来源：{r['source']}。", '',
                  f"> {r['quote']}", '',r['note'], '',f"文章ID：{r['doc_id']}；原文位置：[{r['start']},{r['end']})。", '']
    lines += ['## 贡献、限制与结论','',
      '本项目的贡献是制裁领域的可追溯数据组织、整篇/片段/证据窗口对照、动作证据关联统计及失败边界审计。使用现成模型与框架，不将组合流程称为原创算法。',
      '现有人工定性核验支持继续探索，但正式独立评分和F1仍未完成。新增抽查说明未知文章可能含历史背景、明确措施、支持表态、评论稀释和未实施设想；这些边界应分别呈现，而非强制归入某主题。',
      '目前可得结论是样本报道的议题差异和当前配置下的稳定性差异；不报告总体制裁发生率、已校准风险或因果效应。后续如需性能优劣结论，应使用冻结主题体系与真正完成的独立人工评价。',
      '', '## 证据与复现文件','',
      '- findings_evidence.json：三项发现的统计分母、原文引文、动作与事件ID。',
      '- findings_table.csv：可核对的核心结果表。',
      '- ../interpretation/expanded_audit_selection.json：抽查规则和样本清单。',
      '- ../interpretation/expanded_unknown_audit.json：逐字引文核验与助手判断。',
      '- ../interpretation/method_comparison.csv：方法覆盖与稳定性。']
    lines += ['- ../verification/官方核验说明.md：官方案例核对和时点边界。',
              '', '网上官方材料只能增强具体案例的事实依据，不能代替独立人工主题评价，也不能修复候选抽样的总体覆盖偏差。']
    markdown='\n'.join(lines)+'\n';(target/'研究报告.md').write_text(markdown,encoding='utf-8')
    # HTML includes clickable source evidence and complete escaped audit context.
    content='<html lang="zh-CN"><meta charset="utf-8"><title>研究报告</title><style>body{max-width:1050px;margin:40px auto;padding:20px;font:16px/1.8 sans-serif}pre{white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:100%}summary{cursor:pointer}</style>'
    content+='<h1>研究报告与证据材料</h1><img src="coverage.png"><img src="evidence_findings.png"><pre>'+html.escape(markdown)+'</pre>'
    for r in audits:
        content+='<details><summary>'+html.escape(r['title'])+'：查看全文</summary><pre>'+html.escape(articles[r['doc_id']]['text'])+'</pre></details>'
    for e in evidence:
        content+='<p><a href="'+html.escape(e['source_url'],quote=True)+'">'+html.escape(e['title'])+'：新闻来源</a></p>'
        v=official[e['finding_id']]
        content+='<p><a href="'+html.escape(v['source_url'],quote=True)+'">'+e['finding_id']+'：官方核验来源</a> — '+html.escape(v['report_wording'])+'</p>'
    (target/'研究报告.html').write_text(content+'</html>',encoding='utf-8')
    after={m:digest((output/'experiments'/m/'article_topics.jsonl').read_bytes()) for m in methods}
    write_json(target/'report_checks.json',{'assignments_unchanged':before==after,
       'expanded_audit_cases':len(audits),'development_only':True,'finding_cases':len(evidence),
       'exact_quotes_verified':True,'independent_human_accuracy_reported':False,
       'official_core_supported_cases':[r['finding_id'] for r in official.values() if r['core_event_supported']],
       'later_official_context_only':[r['finding_id'] for r in official.values() if r['later_than_news']]})
    return target


if __name__=='__main__':
    print(build(ROOT/'02_文本分析/分析结果/主题分析_全量'))
