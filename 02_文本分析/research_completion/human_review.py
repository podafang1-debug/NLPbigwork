"""Independent review exports and fail-closed, chronological calibrated-model evaluation."""
import argparse
import csv
import html
import json
import random
from collections import Counter, defaultdict
from datetime import date, timedelta
from urllib.parse import urlparse

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import brier_score_loss, log_loss, precision_recall_fscore_support

from topic_analysis.common import ROOT, digest, read_json, read_jsonl, write_csv, write_json, write_jsonl
from .attitudes import OUT


def load_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def preserve(path, rows, identity):
    old = {r[identity]: r for r in load_csv(path)} if path.exists() else {}
    if old and set(old) != {r[identity] for r in rows}:
        raise ValueError('Frozen review task set changed; use a new directory')
    merged = []
    for row in rows:
        previous = old.get(row[identity])
        if previous:
            for key in ('doc_id','action_id','source','target','as_of_date'):
                if key in row and row[key] != previous.get(key):
                    raise ValueError('Review identity mismatch')
        merged.append(previous or row)
    write_csv(path,merged)


def page(path, title, instructions, cards):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text('<!doctype html><meta charset="utf-8"><title>'+html.escape(title)+'</title>'
        '<style>body{max-width:1050px;margin:30px auto;padding:20px;font:17px/1.65 sans-serif}'
        'pre{white-space:pre-wrap;overflow-wrap:anywhere}article{border-top:2px solid #bbb;margin:36px 0}'
        'h2{color:#164a76}</style><h1>'+html.escape(title)+'</h1><p>'+html.escape(instructions)+'</p>'
        + ''.join(cards),encoding='utf-8')


def export():
    target = OUT / 'human_review'
    data = ROOT / '02_文本分析/原始抽取/交付包/data'
    actions = {a['action_id']:a for a in read_jsonl(data/'policy_actions.jsonl')}
    texts = {r['doc_id']:r for r in read_jsonl(data/'article_texts.jsonl')}
    articles = {r['doc_id']:r for r in read_jsonl(data/'articles.jsonl')}
    split = {r['doc_id']:r['split'] for r in read_jsonl(ROOT/'02_文本分析/分析结果/主题分析_全量/audit/review_split.jsonl')}
    # Split first; draw a fixed number within each independent-review split. No posterior confidence sampling.
    tasks, cards = [], []
    rng = random.Random(20261109)
    for group in ['development','test']:
        pool = sorted(aid for aid,a in actions.items() if split.get(a['doc_id']) == group)
        # One action per document keeps the workload distinct; action extraction recall needs article-level review below.
        by_doc = defaultdict(list)
        for aid in pool:
            by_doc[actions[aid]['doc_id']].append(aid)
        docs = rng.sample(sorted(by_doc), min(20,len(by_doc)))
        for doc in docs:
            aid = rng.choice(by_doc[doc]);a = actions[aid]
            task = {'task_id':digest(['attitude',aid])[:20],'doc_id':doc,'action_id':aid,'split':group,
                    'reviewer':'','reviewer_type':'','sentiment':'','stance':'','strength_level':'',
                    'authentic_economic_action':'','direction_correct':'','phase_correct':'',
                    'missed_action_in_article':'','missed_action_evidence':'','text_quality_ok':'',
                    'evidence_quote':'','notes':''}
            tasks.append(task)
            quoted = '\n'.join(q['quote'] for q in a['action']['evidence'])
            raw = texts[doc].get('display_text') or texts[doc]['text']
            cards.append('<article><h2>'+html.escape(task['task_id'])+' ('+group+')</h2><p>'
                         +html.escape(articles[doc]['title'])+'</p><pre>待核动作：'
                         +html.escape(json.dumps({k:a[k] for k in ['source_country','target_country_code','phase','target_scope']},ensure_ascii=False))
                         +'\n'+html.escape(quoted)+'</pre><details><summary>展开完整原文并检查遗漏</summary><pre>'
                         +html.escape(raw)+'</pre></details></article>')
    preserve(target/'文本任务人工填写.csv',tasks,'task_id')
    write_jsonl(target/'文本任务冻结清单.jsonl',tasks)
    page(target/'文本任务人工审核.html','文本任务人工审核（40项）',
         '先独立判断再对照机器建议。文章情感：negative/neutral/positive/mixed/uncertain；针对所示政策的引述立场：support/oppose/descriptive/mixed/uncertain。'
         '强度按form_v1讨论规则填1/2/3/uncertain：1价格成本型，2有约束的许可/禁令/资产措施，3正文明确全贸易或全面禁运；它不衡量经济损失，'
         '高关税等不能合理分级时填uncertain。真实性、方向、阶段、遗漏、正文质量填yes/no/uncertain。'
         '每条填写reviewer和reviewer_type=human，判断依据填逐字原文。测试项不能用于改提示或阈值。',cards)

    features = load_csv(data/'dyad_week_features.csv')
    private, panel, cards = [], [], []
    rng = random.Random(20261110)
    for period in ['train','validation','historical_test','latest_period_diagnostic']:
        eligible = [r for r in features if r['time_split']==period and r['split_safe_for_evaluation']=='True'
                    and r['outcome_window_complete']=='True']
        for observation in ['positive','unlabeled']:
            pool = sorted([r for r in eligible if r['label_observation']==observation],
                          key=lambda r:(r['as_of_date'],r['imposer_country_iso3'],r['target_country_iso3']))
            chosen = rng.sample(pool,min(12,len(pool)))
            for row in chosen:
                tid=digest(['window',row['imposer_country_iso3'],row['target_country_iso3'],row['as_of_date']])[:20]
                record={'task_id':tid,'source':row['imposer_country_iso3'],'target':row['target_country_iso3'],
                        'as_of_date':row['as_of_date'],'window_end':row['label_window_end'],'split':period,
                        'reviewer':'','reviewer_type':'','event_label':'','coverage_complete':'',
                        'source_scope_id':'','source_urls':'','event_date':'','evidence_quote':'','coverage_notes':''}
                panel.append(record)
                private.append({**record,'sampling_stratum':observation,'selection_probability':len(chosen)/len(pool),
                                'sampling_population':len(pool)})
                cards.append('<article><h2>'+tid+'</h2><p>'+html.escape(f"{record['source']} → {record['target']}；未来窗口 ({record['as_of_date']}, {record['window_end']}]；{period}")
                             +'</p><p>核查指定官方渠道是否存在新增或升级经济限制；未检索到报道不能直接填写无事件。</p></article>')
    preserve(target/'预测窗口人工填写.csv',panel,'task_id')
    write_jsonl(target/'PRIVATE_窗口抽样权重.jsonl',private)
    page(target/'预测窗口人工审核.html','预测窗口独立审核（96项）',
         '填写event_label=1/0/uncertain。1需政策日期、原文证据和官方链接；0需先确认预先约定渠道与整段窗口已完整审核。'
         '所有项都需coverage_complete=yes及相同source_scope_id；只检索抽样新闻不足以证明无事件。'
         '先在渠道口径.json定义并确认审核渠道，再填表。样本按机器正例/未标记分层抽取，类别隐藏，评价使用抽样权重；'
         '这些权重只能还原当前国家周抽样框，不能修复新闻抓取缺失。',cards)
    scope_path=target/'渠道口径.json'
    if not scope_path.exists():
        write_json(scope_path,{'source_scope_id':'','confirmed_by_human':'','policy_definition':
            'Within the prespecified official source channels, a publicly announced new/expanded government economic restriction by source on target during (as_of_date, window_end].',
            'official_channels_by_source':{c:[] for c in ['AUS','CAN','CHN','JPN','KOR','MEX','USA']},
            'window_search_protocol':'','coverage_limitations':'','complete':False})
    write_json(target/'manifest.json',{'text_tasks':len(tasks),'forecast_window_tasks':len(panel),
        'text_sampling_seed':20261109,'window_sampling_seed':20261110,
        'text_test_independent_of_training':False,
        'text_boundary':'Held-out human labels, retrospective pretrained model; not unseen-document generalization.',
        'human_gold_completed':False})
    print(target,flush=True)


def validated_panel(rows, frozen, scope):
    """Return accepted independent labels, retaining explicit unknowns as excluded."""
    if not scope.get('complete') or not scope.get('confirmed_by_human') or not scope.get('source_scope_id'):
        raise ValueError('Human source coverage scope not confirmed')
    if not scope.get('window_search_protocol') or any(not x for x in scope['official_channels_by_source'].values()):
        raise ValueError('Missing source channels or full-window search protocol')
    expected_countries={'AUS','CAN','CHN','JPN','KOR','MEX','USA'}
    if set(scope['official_channels_by_source'])!=expected_countries:
        raise ValueError('Source scope must cover all seven core countries')
    channels=[u for values in scope['official_channels_by_source'].values() for u in values]
    if any(urlparse(u).scheme!='https' or not urlparse(u).hostname for u in channels):
        raise ValueError('Declared channels must be HTTPS URLs')
    accepted, seen = [], set()
    for r in rows:
        tid=r['task_id']
        if tid in seen: raise ValueError('Duplicate window review')
        seen.add(tid)
        if tid not in frozen:raise ValueError('Unknown window task')
        expected=frozen[tid]
        if any(r[k]!=expected[k] for k in ['source','target','as_of_date','window_end','split']):
            raise ValueError('Frozen window identity changed')
        if not r.get('event_label') or r['event_label']=='uncertain':continue
        if r['event_label'] not in {'0','1'}:raise ValueError('Label must be 0/1/uncertain')
        if r.get('reviewer_type')!='human' or not r.get('reviewer'):
            raise ValueError('Independent human reviewer required; assistant annotations are not gold')
        if r.get('coverage_complete')!='yes' or r.get('source_scope_id')!=scope['source_scope_id']:
            raise ValueError('Coverage incomplete or source scope mismatch')
        urls=[s.strip() for s in r.get('source_urls','').split('|') if s.strip()]
        if not urls or any(urlparse(u).scheme!='https' for u in urls):raise ValueError('HTTPS source evidence required')
        allowed_hosts={urlparse(u).hostname for country in [r['source'],r['target']]
                       for u in scope['official_channels_by_source'][country]}
        if any(not any(urlparse(u).hostname==h or (urlparse(u).hostname or '').endswith('.'+h) for h in allowed_hosts) for u in urls):
            raise ValueError('Evidence URL outside the predeclared source/target channels')
        if not r.get('coverage_notes'):raise ValueError('Full-window coverage notes required')
        if r['event_label']=='1':
            if not r.get('evidence_quote') or not r['as_of_date']<r.get('event_date','')<=r['window_end']:
                raise ValueError('Positive needs dated evidence inside the future window')
        accepted.append({**r,'label':int(r['event_label']), 'weight':1/expected['selection_probability']})
    return accepted


def calibrated():
    folder=OUT/'human_review'
    rows=validated_panel(load_csv(folder/'预测窗口人工填写.csv'),
                         {r['task_id']:r for r in read_jsonl(folder/'PRIVATE_窗口抽样权重.jsonl')},read_json(folder/'渠道口径.json'))
    train=[r for r in rows if r['split']=='train'];val=[r for r in rows if r['split']=='validation']
    test=[r for r in rows if r['split'] in {'historical_test','latest_period_diagnostic'}]
    for name,part in [('train',train),('validation',val),('test',test)]:
        if len(part)<20 or len({r['label'] for r in part})<2:
            raise ValueError(f'{name}: at least 20 independently reviewed rows with both classes required (still a pilot)')
    if max(r['window_end'] for r in train)>=min(r['as_of_date'] for r in val):raise ValueError('Train label window overlaps calibration')
    if max(r['window_end'] for r in val)>=min(r['as_of_date'] for r in test):raise ValueError('Calibration label window overlaps test')
    from .revised_release import active_data
    features=load_csv(active_data()/'dyad_week_features.csv')
    feature_map={(r['imposer_country_iso3'],r['target_country_iso3'],r['as_of_date']):r for r in features}
    fields=[k for k in features[0] if k.startswith(('candidate_article_count_','action_article_count_','article_count_')) or '_mentions_' in k]
    def matrix(part):
        return np.asarray([[float(feature_map[(r['source'],r['target'],r['as_of_date'])][k] or 0) for k in fields] for r in part])
    def weights(part):
        w=np.asarray([r['weight'] for r in part]);return w/w.mean()
    y=np.asarray([r['label'] for r in train]);v=np.asarray([r['label'] for r in val]);t=np.asarray([r['label'] for r in test])
    model=make_pipeline(SimpleImputer(strategy='median'),StandardScaler(),LogisticRegression(C=1.,max_iter=2000))
    model.fit(matrix(train),y,logisticregression__sample_weight=weights(train))
    calibration=LogisticRegression(C=1.,max_iter=2000)
    calibration.fit(model.decision_function(matrix(val)).reshape(-1,1),v,sample_weight=weights(val))
    pred=calibration.predict_proba(model.decision_function(matrix(test)).reshape(-1,1))[:,1]
    precision,recall,f1,_=precision_recall_fscore_support(t,pred>=.5,average='binary',sample_weight=weights(test),zero_division=0)
    outputs=[{'task_id':r['task_id'],'source':r['source'],'target':r['target'],'as_of_date':r['as_of_date'],
              'probability_in_reviewed_source_scope':float(p),'source_scope_id':r['source_scope_id'],
              'scope':'Independent-source-reviewed pilot; not global event risk or production calibration.'} for r,p in zip(test,pred)]
    write_json(OUT/'calibrated_reviewed_scope/evaluation.json',{'n_train':len(train),'n_calibration':len(val),'n_test':len(test),
        'weighted_brier':float(brier_score_loss(t,pred,sample_weight=weights(test))),
        'weighted_log_loss':float(log_loss(t,pred,sample_weight=weights(test),labels=[0,1])),
        'precision_at_fixed_half':float(precision),'recall_at_fixed_half':float(recall),'f1_at_fixed_half':float(f1),
        'threshold':.5,'features':fields,'source_scope_id':read_json(folder/'渠道口径.json')['source_scope_id'],
        'boundary':'Pilot estimates only for predeclared reviewed channels. Small reviewed sample cannot establish reliable population calibration.'})
    write_jsonl(OUT/'calibrated_reviewed_scope/predictions.jsonl',outputs)
    return outputs


def evaluate_text():
    folder=OUT/'human_review'
    tasks={r['task_id']:r for r in read_jsonl(folder/'文本任务冻结清单.jsonl')}
    predictions={r['action_id']:r for r in read_jsonl(OUT/'attitudes/action_attitudes.jsonl')}
    sentiments={r['doc_id']:r for r in read_jsonl(OUT/'attitudes/article_sentiment.jsonl')}
    source_texts={r['doc_id']:r for r in read_jsonl(ROOT/'02_文本分析/原始抽取/交付包/data/article_texts.jsonl')}
    rows=load_csv(folder/'文本任务人工填写.csv');results={}
    for split in ['development','test']:
        part=[];seen=set()
        for r in rows:
            if r['task_id'] not in tasks:raise ValueError('Unknown human text task')
            if r['task_id'] in seen:raise ValueError('Duplicate text review')
            seen.add(r['task_id'])
            task=tasks[r['task_id']]
            if any(task[k]!=r[k] for k in ['doc_id','action_id','split']):raise ValueError('Frozen text identity changed')
            if r['split']!=split or not r['reviewer']:continue
            if r['reviewer_type']!='human':raise ValueError('Assistant annotations cannot serve as human gold')
            if not r['evidence_quote']:raise ValueError('Human text evidence required')
            raw=source_texts[r['doc_id']]['text']
            display=source_texts[r['doc_id']].get('display_text') or raw
            if r['evidence_quote'] not in raw and r['evidence_quote'] not in display:
                raise ValueError('Human evidence must be an exact source substring')
            allowed={'sentiment':{'negative','neutral','positive','mixed','uncertain'},
                     'stance':{'support','oppose','descriptive','mixed','uncertain'},
                     'strength_level':{'1','2','3','uncertain'}}
            for name,values in allowed.items():
                if r[name] and r[name] not in values:raise ValueError('Invalid human text label: '+name)
            part.append(r)
        scores={}
        for field,lookup in [('sentiment',lambda r:sentiments[r['doc_id']]['sentiment']['label']),
                             ('stance',lambda r:predictions[r['action_id']]['stance_toward_this_action']['label']),
                             ('strength_level',lambda r:str(predictions[r['action_id']]['strength']['level_proposal']))]:
            complete=[r for r in part if r[field] and r[field] not in {'uncertain','mixed'}]
            if not complete:
                scores[field]={'n':0,'macro_f1':None};continue
            truth=[r[field] for r in complete];pred=[lookup(r) for r in complete]
            _,_,f1,_=precision_recall_fscore_support(truth,pred,average='macro',zero_division=0)
            scores[field]={'n':len(complete),'macro_f1':float(f1),
                           'agreement':sum(a==b for a,b in zip(truth,pred))/len(truth),
                           'uncertain_predictions':pred.count('uncertain')+pred.count('None')}
        results[split]={'independent_human_rows':len(part),'scores':scores,
                        'boundary':'Uncertain/mixed human labels excluded and counts disclosed; small selected subset, not population accuracy.'}
    if not any(r['independent_human_rows'] for r in results.values()):
        raise ValueError('No independent human ratings; refusing to fabricate evaluation')
    write_json(folder/'文本任务评价.json',results)
    return results


def evaluate_upstream():
    """A small reviewed retrieval diagnostic; no generalization claim from twenty cases."""
    source=ROOT/'02_文本分析/分析结果/上游接入核验/review20'
    originals={r['sample_id']:r for r in read_jsonl(source/'随机20篇原文.jsonl')}
    ratings=load_csv(source/'人工核验填写.csv')
    accepted=[];seen=set()
    for r in ratings:
        if r['sample_id'] in seen:raise ValueError('Duplicate upstream review')
        seen.add(r['sample_id'])
        if r['sample_id'] not in originals:raise ValueError('Unknown upstream review')
        original=originals[r['sample_id']]['article']
        if r['url']!=original['url']:raise ValueError('Frozen upstream URL changed')
        if r['human_reviewed'].strip().lower() not in {'yes','true','1','是'}:continue
        if r['is_policy_related'].strip().lower() in {'uncertain','不确定',''}:continue
        if r['is_policy_related'].strip().lower() not in {'yes','no'}:raise ValueError('Policy label must be yes/no/uncertain')
        if not r['evidence_quote'] or r['evidence_quote'] not in original['text']:
            raise ValueError('Human upstream judgment requires an exact source quote')
        accepted.append((r,original))
    if not accepted:raise ValueError('No human-reviewed upstream labels; refusing to fabricate accuracy')
    truth=[int(r['is_policy_related'].strip().lower()=='yes') for r,a in accepted]
    metrics=[]
    for threshold in [1,3]:
        pred=[int(int(a.get('kw_hits') or 0)>=threshold) for r,a in accepted]
        p,r,f1,_=precision_recall_fscore_support(truth,pred,average='binary',zero_division=0)
        metrics.append({'threshold':threshold,'n':len(truth),'precision':float(p),'recall':float(r),'f1':float(f1)})
    result={'metrics':metrics,'scope':'Retrieval of specific government external economic policy signals, including proposed, relief and historical cases; not event occurrence.',
            'review_mode':'Must be disclosed by reviewer: independent before suggestions or assistant-assisted verification.',
            'boundary':'Twenty-case diagnostic only. This cannot establish population false-positive rate or end-to-end extraction accuracy.'}
    write_json(OUT/'human_review/上游关键词人工诊断.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['export','evaluate-upstream','evaluate-text','calibrated'])
    args=parser.parse_args()
    {'export':export,'evaluate-upstream':evaluate_upstream,'evaluate-text':evaluate_text,'calibrated':calibrated}[args.command]()
