"""Local reading packets and source-checked judgments written by the current assistant.

No model API, network access, generated labels or human-gold conversion.
"""
import argparse
import json
import html
from collections import Counter
from pathlib import Path

from topic_analysis.common import ROOT,digest,read_json,read_jsonl,write_json,write_jsonl,write_csv
from .attitudes import OUT
from .unified_review import workspace
from .human_review import load_csv

FOLDER=OUT/'assistant_audit'


def prepare():
    w=workspace()
    index=read_json(FOLDER/'document_index.json')
    data=ROOT/'02_文本分析/原始抽取/交付包/data'
    actions={a['action_id']:a for a in read_jsonl(data/'policy_actions.jsonl')}
    articles={a['doc_id']:a for a in read_jsonl(data/'articles.jsonl')}
    keys={r['blind_id']:r['experiment'] for r in read_jsonl(ROOT/'02_文本分析/分析结果/主题分析_全量/review/PRIVATE_method_key.jsonl')}
    packets=[]
    for item in index:
        tasks=[r for r in w['records'] if r['doc']==item['doc_id']]
        text=[r for r in tasks if r['group']=='text']
        topics=[r for r in tasks if r['group']=='topic']
        packets.append({**item,'title':tasks[0]['title'],'text':w['texts'][item['doc_id']],
            'available_date':articles[item['doc_id']].get('available_date'),
            'all_retained_actions':[{k:a[k] for k in ['action_id','source_country','target_country_code','target_scope','phase']}
              | {'tools':a['action']['measure_types']} for a in actions.values() if a['doc_id']==item['doc_id']],
            'text_action':actions[text[0]['row']['action_id']] if text else None,
            'topic_proposals':{keys[t['id']]:[{'label':p['label'],'keywords':p['keywords'][:8]} for p in t['context']['待评主题']] for t in topics}})
    write_json(FOLDER/'reading_packets.json',packets)


def show(start,end):
    for r in read_json(FOLDER/'reading_packets.json')[start-1:end]:
        print('\n===== '+r['audit_doc_id']+' '+r['title']+' =====')
        print('可用日期:',r['available_date'])
        if r['text_action']:print('已提取动作清单:',json.dumps(r['all_retained_actions'],ensure_ascii=False))
        if r['text_action']:
            a=r['text_action'];print('待核动作:',json.dumps({k:a[k] for k in ['source_country','target_country_code','target_scope','phase']},ensure_ascii=False))
            print(json.dumps(a['action'],ensure_ascii=False))
        if r['topic_proposals']:print('五种主题结果:',json.dumps(r['topic_proposals'],ensure_ascii=False))
        print('完整正文:\n'+r['text'])


def windows_prepare():
    data=ROOT/'02_文本分析/原始抽取/交付包/data'
    events={r['event_id']:r for r in read_jsonl(data/'policy_events.jsonl')}
    outcomes=load_csv(data/'positive_outcomes.csv')
    rows=load_csv(OUT/'human_review/预测窗口人工填写.csv')
    packet=[]
    for i,r in enumerate(rows,1):
        matched=[x for x in outcomes if x['imposer_country_iso3']==r['source']
                 and x['target_country_iso3']==r['target'] and x['strict_outcome_eligible']=='True'
                 and r['as_of_date']<x['event_date']<=r['window_end']]
        candidates=[]
        for x in matched:
            e=events[x['event_id']]
            candidates.append({'event_id':x['event_id'],'event_date':x['event_date'],
                'first_available_date':x['first_available_date'],'target_scope':x['target_scope'],
                'date_basis':x['date_basis'],'tools':e['measure_types'],
                'evidence':e['evidence']})
        packet.append({'audit_window_id':f'W{i:03d}',**r,'candidates':candidates})
    write_json(FOLDER/'window_packets.json',packet)


def windows_show(start,end):
    for r in read_json(FOLDER/'window_packets.json')[start-1:end]:
        print('\n===',r['audit_window_id'],r['source']+'->'+r['target'],r['as_of_date'],r['window_end'],'===')
        if not r['candidates']:print('无严格日期的已收录正例；抽样新闻无完整覆盖证明。')
        for e in r['candidates'][:1]:
            print(json.dumps({k:v for k,v in e.items() if k!='evidence'},ensure_ascii=False))
            for ev in e['evidence'][:1]:
                print('来源:',ev['source_url'])
                for q in ev['quotes']:print(q['quote'])


def assemble():
    """Expand only explicitly authored judgments; never manufacture unseen review labels."""
    w=workspace();packets={r['audit_doc_id']:r for r in read_json(FOLDER/'reading_packets.json')}
    authored=[r for p in sorted(Path(__file__).parent.glob('direct_judgments*.json')) for r in read_json(p)]
    if len(authored)!=len(packets) or {r['doc'] for r in authored}!=set(packets):
        raise ValueError('Each remaining article must have one explicitly authored judgment')
    by_doc={}
    for r in authored:
        p=packets[r['doc']]
        if r['quote'] not in p['text']:raise ValueError('Non-verbatim reading evidence: '+r['doc'])
        if r.get('missing_quote') and r['missing_quote'] not in p['text']:
            raise ValueError('Missing-action candidate quote mismatch: '+r['doc'])
        if set(r.get('topics',{}))!=set(p['topic_proposals']):
            raise ValueError('Every topic-method task needs an authored judgment: '+r['doc'])
        by_doc[p['doc_id']]={**r,'source_text_sha256':digest(p['text'].encode())}
    method_key={r['blind_id']:r['experiment'] for r in read_jsonl(ROOT/'02_文本分析/分析结果/主题分析_全量/review/PRIVATE_method_key.jsonl')}
    windows={r['task_id']:r for r in read_json(FOLDER/'window_packets.json')}
    judgments=read_json(Path(__file__).with_name('direct_window_judgments.json'))
    positive=set(judgments['reported_positive_windows']);unknown=set(judgments['uncertain_windows'])
    if positive & unknown or positive|unknown != set(range(1,97)):
        raise ValueError('All 96 window decisions must be explicitly covered exactly once')
    upstream={r['sample_id']:r for r in read_jsonl(OUT/'assistant_review20/助手预标注.jsonl')}
    original_texts={r['doc_id']:r['text'] for r in read_jsonl(ROOT/'02_文本分析/原始抽取/交付包/data/article_texts.jsonl')}
    results=[]
    for t in w['records']:
        base={'uid':t['uid'],'group':t['group'],'task_id':t['id'],'title':t['title'],
              'status':'assistant_review_complete','reviewer_type':'assistant','reviewer':'current_assistant',
              'is_human_gold':False,'external_model_called':False}
        if t['group']=='upstream':
            r=upstream[t['id']]
            results.append({**base,'conclusion':r['policy_signal'],'judgment':r,'note':r['reason'],
                            'quote':r['quote'],'doc_id':t['doc']})
        elif t['group']=='text':
            r=by_doc[t['doc']]
            for f in ['sentiment','stance','strength','authentic','direction','phase']:
                if f not in r:raise ValueError('Incomplete text judgment: '+r['doc'])
            results.append({**base,'conclusion':r['authentic'],'judgment':r,'note':r['note'],
                            'quote':r['quote'],'doc_id':t['doc'],'action_id':t['row']['action_id']})
        elif t['group']=='topic':
            r=by_doc[t['doc']];method=method_key[t['id']];verdict=r['topics'][method]
            if verdict not in {'supported','partial','unsupported','unassigned'}:raise ValueError('Unknown topic verdict')
            results.append({**base,'conclusion':verdict,'method':method,'note':r.get('topic_note',r['note']),
                            'quote':r['quote'],'doc_id':t['doc'],'audit_doc_id':r['doc'],
                            'proposed_topics':t['context']['待评主题'],
                            'boundary':'Qualitative assistant judgment, not blinded human accuracy or topic F1.'})
        else:
            r=windows[t['id']];i=int(r['audit_window_id'][1:]);good=i in positive
            evidence=[]
            for e in r['candidates'][:1]:
                for ev in e['evidence']:
                    for q in ev['quotes']:
                        if original_texts[ev['doc_id']][q['start']:q['end']]!=q['quote']:
                            raise ValueError('Window source evidence mismatch')
                evidence.append(e)
            result={**base,'audit_window_id':r['audit_window_id'],'source':r['source'],'target':r['target'],
                    'as_of_date':r['as_of_date'],'window_end':r['window_end'],
                    'conclusion':'reported_positive' if good else 'uncertain',
                    'note':judgments['notes'].get(r['audit_window_id'],
                      '本窗口未见严格日期的收录正例；当前为抽样语料且无完整官方渠道覆盖证明，不能确认无事件，审核结论为不确定。'),
                    'source_evidence':evidence,'corpus_label_only':True,'confirmed_negative':False,
                    'eligible_for_human_gold_calibration':False}
            if i==60:
                replacement=judgments['W060_replacement']
                if replacement['quote'] not in original_texts[replacement['source_doc_id']]:raise ValueError('Replacement quote mismatch')
                result['alternative_source_support']=replacement
            results.append(result)
    if len(results)!=456 or len({r['uid'] for r in results})!=456:raise ValueError('Incomplete task coverage')
    for group in ['upstream','text','forecast','topic']:
        rows=[r for r in results if r['group']==group]
        write_jsonl(FOLDER/(group+'_review.jsonl'),rows)
        write_csv(FOLDER/(group+'_审核结果.csv'),rows)
    write_jsonl(FOLDER/'全部456项审核结果.jsonl',results)
    write_json(FOLDER/'已阅读原文判断.json',authored)
    write_json(FOLDER/'修正覆盖表.json',read_json(Path(__file__).with_name('direct_corrections.json')))
    summaries={g:dict(Counter(r['conclusion'] for r in results if r['group']==g))
               for g in ['upstream','text','forecast','topic']}
    summary={'total':456,'all_tasks_reviewed':True,'groups':summaries,'full_remaining_reading_packets':len(packets),
             'reviewer_type':'assistant','external_model_calls':0,'human_gold_rows_created':0,
             'source_quotes_exact':True,'independent_human_accuracy':None,'real_event_probability_validated':False,
             'boundary':'Review completed, including explicit uncertainty. News-source support is not independently established real-world truth.',
             'original_cluster_labels_changed':False,'original_human_rating_files_changed':False}
    write_json(FOLDER/'审核完成状态.json',summary)
    details=[]
    for r in results:
        a='<article><h3>'+html.escape(r['task_id']+' '+r['title'])+'</h3><p><b>'+html.escape(r['conclusion'])+'</b> · '+html.escape(r['note'])+'</p>'
        if r.get('quote'):a+='<blockquote>'+html.escape(r['quote'])+'</blockquote>'
        a+='<details><summary>完整审核记录及证据</summary><pre>'+html.escape(json.dumps(r,ensure_ascii=False,indent=2))+'</pre></details>'
        if r.get('doc_id') in w['texts']:
            a+='<details><summary>原文</summary><pre>'+html.escape(w['texts'][r['doc_id']])+'</pre></details>'
        details.append(a+'</article>')
    intro='<h1>全部456项助手审核已完成</h1><p>由当前助手读取本地材料逐项判断，没有调用DeepSeek或其他外部模型。无需再逐项填写人工表。</p>'
    intro+='<p>上游20篇、文本40项、预测96窗、主题300项均有审核记录。不确定也是审核结论；不伪装成人工金标准，不把无报道当无事件。</p>'
    intro+='<pre>'+html.escape(json.dumps(summaries,ensure_ascii=False,indent=2))+'</pre>'
    intro+='<p>supported：主题有依据；partial：只部分覆盖或存在命名/对象混合；unsupported：主题不被正文支持；unassigned：原模型留未知。'
    intro+='reported_positive：现有报道支持窗口内政策信号，未独立核验为现实真值。</p>'
    content='<!doctype html><html lang="zh"><meta charset="utf-8"><title>全部审核结果</title><style>body{max-width:1100px;margin:30px auto;padding:20px;font:17px/1.7 sans-serif}article{border-top:1px solid #abc;margin:24px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:650px;overflow:auto}summary{cursor:pointer;color:#125a83}blockquote{border-left:3px solid #abc;padding:8px}</style>'+intro+''.join(details)+'</html>'
    (OUT/'全部审核结果.html').write_text(content,encoding='utf-8')
    lines=['# 全部456项助手审核结果','', '本轮由当前助手直接读取本地材料，未调用DeepSeek或其他外部模型。全部审核项目已形成逐项结论，不需要用户继续逐项填表。',
      '', '已阅读剩余93份原文包（覆盖40项文本和60篇×5方法主题评价），并结合前20篇原文审核，逐个核对96个预测窗口的日期和现有证据。',
      '', '## 审核覆盖','', '|任务|结论分布|','|---|---|']
    lines += [f'|{g}|{json.dumps(v,ensure_ascii=False)}|' for g,v in summaries.items()]
    lines += ['', '96窗中44窗为报道支持的正例，52窗不确定，没有把任何未标记窗口改成确认负例。正例窗有重叠，不能把44窗称44个独立事件。',
      '', '## 需要在研究中修正的关键问题','',
      '- CEIEC资产/交易冻结被额外标为出口管制；澳5G准入禁令被错归出口管制；核合作豁免工具过具体。',
      '- 中加关税“降低”被记为新增/升级；媒体稀土禁供推测被记为官方威胁；法院裁决目标错成USA→USA。',
      '- 2021年旧正文的可用日期为2025，不能用于2025新增与严格时间分析。',
      '- 1260H军方企业清单不能直接当2025已实施出口禁令；采购限制与出口管制不是同一个工具。',
      '- 6月23日周二报道称周一宣布，旧记录把报道日当政策日；W083左边界资格不稳，撤销确定正例。',
      '- 美国FCC对所有境外路由器认证限制的双边目标不明确：W076/W080保留不确定。',
      '- 朝鲜、以色列、芬太尼、导弹和基因测序主题出现明显错配；unsupported只在审核解释视图排除，不伪称模型原始聚类已改正。',
      '- “full”正文仍有付费墙残段、重复全文、混入作者简介、拼接多篇新闻及标题乱码。',
      '', '## 产物及使用','',
      '- 全部456项审核结果.jsonl以及四类审核结果CSV/JSONL：逐项结论、原因和证据。',
      '- 已阅读原文判断.json：93份原文的独立阅读意见及每种方法判断。',
      '- 修正覆盖表.json：明确动作字段修正建议；原始冻结交付、事件归并和特征矩阵保持可追溯。使用修正动作重新做预测前，必须同步重建事件和特征，不能与旧矩阵混用。',
      '- 拟补动作保留在阅读意见missing_quote中，未强造日期/国别或无依据批量新增。',
      '', '这些是助手审核结果，不是独立人工金标准。不报告人工准确率，不据此声称真实事件概率完成校准。证据不充分的任务已经审结为“不确定”，不再要求用户为了凑完成数填0。', '']
    (FOLDER/'审核结论.md').write_text('\n'.join(lines),encoding='utf-8')
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['prepare','show','windows-prepare','windows-show','assemble']);p.add_argument('--start',type=int,default=1);p.add_argument('--end',type=int,default=1);args=p.parse_args()
    {'prepare':lambda:prepare(),'show':lambda:show(args.start,args.end),
     'windows-prepare':lambda:windows_prepare(),'windows-show':lambda:windows_show(args.start,args.end),
     'assemble':lambda:print(json.dumps(assemble(),ensure_ascii=False,indent=2))}[args.command]()
