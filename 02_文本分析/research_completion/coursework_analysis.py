"""Coursework summaries and reviewed statistics over the immutable model outputs."""
import copy
import csv
import html
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from topic_analysis.common import ROOT,read_json,read_jsonl,write_json,write_csv,write_jsonl
from topic_analysis.analysis import membership_tables,event_topic_rows,refresh_action_links
from topic_analysis.interpretation import localized_dyads
from .revised_release import active_data
from .attitudes import OUT

METHODS={'tfidf_document':'词频整篇','semantic_document':'语义整篇','semantic_segments':'语义片段',
         'semantic_evidence':'语义证据','semantic_bertopic':'BERTopic'}
PHASES={'new_or_upgrade':'新增或升级','preparation':'准备信号','relief':'缓和'}
LABELS={'support':'支持','oppose':'反对','descriptive':'描述','mixed':'混合','uncertain':'不确定',
        'positive':'正面','negative':'负面','neutral':'中性'}
EVIDENCE_SUMMARIES={
0:'报道围绕关税加征、反制及进口限制展开，常同时包含暂停、豁免与谈判。阅读时需区分宣布与生效日期，并把双方反制拆为两个方向。',
1:'报道把涉华名单措施与香港、新疆等议题联系起来。旅行限制、政治表态和经济工具常混在同段，只有原文明确的经济措施进入核心事件。',
2:'报道围绕芯片、设备、许可要求和实体清单组织技术限制。被列名企业、出口目的地及许可范围应分别记录，不能把许可要求一概称为全面禁运。',
3:'报道讨论中澳商品准入、壁垒解除和关系恢复。煤炭、葡萄酒等历史限制与仍存障碍并列，需要区分解除汇总和新的政策公告。',
4:'报道讨论俄罗斯相关制裁、被指规避措施的企业与贸易活动。范围外国家作为背景保留，七国之间的直接经济措施才进入核心国家对统计。',
5:'报道围绕伊朗石油贸易、关联企业和运输金融限制展开。对交易的评论或市场影响不等于新政策，具名措施与背景说明分别解释。'}


def load_csv(path):
    with Path(path).open(encoding='utf-8-sig') as stream:return list(csv.DictReader(stream))


def run():
    data=active_data();directory=data.parent;dest=directory/'coursework';dest.mkdir(parents=True,exist_ok=True)
    actions=read_jsonl(data/'policy_actions.jsonl');events=read_jsonl(data/'policy_events.jsonl')
    articles={a['doc_id']:a for a in read_jsonl(data/'articles.jsonl')}
    from .full_corpus import topic_root
    topic_out=topic_root(data);full=topic_out.name!= '主题分析_全量'
    prepared=read_jsonl(topic_out/'prepared/articles.jsonl')
    by_doc=defaultdict(list)
    for a in actions:
        if a.get('analysis_eligible',True):by_doc[a['doc_id']].append(a)
    rows=[]
    for p in prepared:
        r={**p,**articles[p['doc_id']]};aa=by_doc[p['doc_id']]
        r['dyads']=sorted({a['source_country']+'->'+a['target_country_code'] for a in aa if a['source_country'] and a['target_country_code']})
        r['phases']=sorted({a['phase'] for a in aa});r['measure_types']=sorted({v for a in aa for v in a['action']['measure_types']})
        r['event_ids']=sorted({a['event_id'] for a in aa if a['event_id']});rows.append(r)
    clean=[r for r in rows if not r.get('coursework_quality',{}).get('exclude_from_clean_topic_statistics')]
    clean_ids={r['doc_id'] for r in clean}
    cfg=read_json(topic_out/'effective_config.json')
    reviews=read_jsonl(OUT/'assistant_audit/topic_review.jsonl');review={(r['method'],r['doc_id']):r for r in reviews}
    overview=[];topic_articles=[]
    for method in cfg['experiments']:
        original=topic_out/'experiments'/method
        assignments=read_jsonl(original/'article_topics.jsonl');adjusted=[]
        for a in assignments:
            a=copy.deepcopy(a);r=review.get((method,a['doc_id']))
            a['coursework_assessment']=r['conclusion'] if r and not full else 'not_reviewed_for_current_fit'
            if r and not full and r['conclusion'] in {'unsupported','unassigned'}:
                a.update(topics=[],primary_topic=-1,topic_weights={},status='coursework_review_abstention')
            if a['doc_id'] not in clean_ids:
                a.update(topics=[],primary_topic=-1,topic_weights={},status='coursework_quality_excluded')
            adjusted.append(a)
        target=directory/'topics'/method/'reviewed'
        write_jsonl(target/'article_topics.jsonl',adjusted)
        for name,table in membership_tables(clean,adjusted,events,cfg).items():write_csv(target/(name+'.csv'),table)
        units=refresh_action_links(read_jsonl(original/'units.jsonl'),actions);labels=np.load(original/'labels.npy',allow_pickle=False)
        allowed={a['doc_id'] for a in adjusted if a['topics'] and a['doc_id'] in clean_ids}
        keep=[(u,label) for u,label in zip(units,labels) if u['doc_id'] in allowed]
        write_csv(target/'event_topics.csv',event_topic_rows(clean,[u for u,l in keep],[l for u,l in keep],events))
        joined=[{**u,'topic':int(l)} for u,l in keep]
        write_csv(target/'evidence_core7.csv',localized_dyads(joined,actions,{r['doc_id']:r for r in clean}))
        counts=Counter(r['conclusion'] for r in reviews if r['method']==method)
        overview.append({'method':method,'method_zh':METHODS[method],'reviewed_articles':sum(counts.values()),
            **{k:counts[k] for k in ['supported','partial','unsupported','unassigned']},
            'fully_supported_share':counts['supported']/sum(counts.values()),
            'supported_or_partial_share':(counts['supported']+counts['partial'])/sum(counts.values()),
            'clean_statistic_articles':len(clean),'assigned_after_review_and_quality':sum(bool(a['topics']) and a['doc_id'] in clean_ids for a in adjusted),
            'basis':'Existing assistant judgments accepted as coursework review; partial is not fully correct.'})
        overview[-1]['evaluation_scope']='historical_1800_corpus_only_not_current_full_corpus_fit' if full else 'current_fit'
        named_path=topic_out/'interpretation'/method/'topics_named.json'
        named=read_json(named_path) if named_path.exists() else read_json(original/'topics.json')
        for t in named:
            if 'label' not in t:t={**t,'label':METHODS[method]+'主题 '+str(t['topic'])+' '+ ' '.join(t['keywords'][:3])}
            examples=[]
            for rep in t['representatives']:
                if rep['doc_id'] in allowed:
                    text=rep['text'];examples.append({'doc_id':rep['doc_id'],'title':articles[rep['doc_id']]['title'],
                        'quote':text[:min(500,len(text))],'start':rep['start'],'end':rep['start']+min(500,len(text)),
                        'source_url':articles[rep['doc_id']]['source_url']})
                    if len(examples)==2:break
            keywords=t['keywords'][:8]
            topic_articles.append({'method':method,'topic':t['topic'],'label':t['label'],
                'summary':EVIDENCE_SUMMARIES[t['topic']] if method=='semantic_evidence' and not full else '本主题围绕“'+t['label']+'”组织新闻。关键词包括'+ '、'.join(keywords[:5])+ '。主题名称由当前聚类关键词生成，尚未独立审核；主题归属不代表新政策发生。',
                'summary_kind':'AI辅助主题简介，基于已核阅名称、关键词与逐字代表片段；非外部生成模型实验',
                'keywords':keywords,'examples':examples})
    write_csv(dest/'主题方法审核评价.csv',overview);write_json(dest/'主题摘要与证据.json',topic_articles)
    text=read_jsonl(OUT/'assistant_audit/text_review.jsonl')
    evaluation=[]
    for field in ['authentic','direction','phase']:
        counts=Counter(r['judgment'][field] for r in text)
        evaluation.append({'task':field,'sample_size':len(text),**{k:counts[k] for k in ['yes','no','uncertain']},
            'affirmative_share':counts['yes']/len(text),
            'meaning':'Audit affirmation of original action or field; authenticity is not a model confusion-matrix accuracy.'})
    write_csv(dest/'动作审核问题汇总.csv',evaluation)
    cases=[r for r in read_jsonl(directory/'attitudes/action_attitudes.jsonl') if r.get('stance_reviewed')]
    write_jsonl(dest/'立场案例.jsonl',cases)
    sentiments=[r for r in read_jsonl(directory/'attitudes/article_sentiment.jsonl') if r.get('annotation_origin')=='current_assistant_direct_reading']
    stance=Counter(r['stance_toward_this_action']['label'] for r in cases)
    emotion=Counter(r['sentiment']['label'] for r in sentiments)
    write_csv(dest/'立场案例分布.csv',[{'label':k,'label_zh':LABELS[k],'cases':v,'denominator':len(cases)} for k,v in sorted(stance.items())])
    write_csv(dest/'情感案例分布.csv',[{'label':k,'label_zh':LABELS[k],'articles':v,'denominator':len(sentiments)} for k,v in sorted(emotion.items())])
    count_metrics=read_json(directory/'count_forecast/evaluation.json')['metrics']
    comparisons=[]
    for phase in PHASES:
        for split in ['validation','historical_test','latest_period_diagnostic']:
            group=[r for r in count_metrics if r['phase']==phase and r['split']==split]
            baseline=next(r for r in group if r['method']=='trailing_90d')
            llm=next(r for r in group if r['method']=='poisson_structured_signals');best=min(group,key=lambda r:r['mae'])
            comparisons.append({'phase':phase,'split':split,'trailing_90d_mae':baseline['mae'],'structured_signals_mae':llm['mae'],
                'structured_relative_to_trailing_pct':100*(baseline['mae']-llm['mae'])/baseline['mae'],
                'lowest_mae_method':best['method'],'minimum_mae':best['mae'],
                'interpretation':'Descriptive comparison; no post-test method selection or tuning.'})
    write_csv(dest/'计数预测增量比较.csv',comparisons)
    # Compare nested feature sets within the same model family. Comparing
    # only against a frequency baseline cannot isolate the text contribution.
    increments=[]
    for phase in PHASES:
        for split in ['validation','historical_test','latest_period_diagnostic']:
            group={r['method']:r for r in count_metrics if r['phase']==phase and r['split']==split}
            for before,after,added in [('poisson_event_lags','poisson_news','news_counts'),
                                       ('poisson_news','poisson_reliable_signals','reliable_text_signals'),
                                       ('poisson_news','poisson_structured_signals','structured_text_signals'),
                                       ('poisson_reliable_signals','poisson_structured_signals','all_candidates_vs_reliable_only'),
                                       ('poisson_structured_signals','poisson_semantic_signals','fold_local_semantic_signals')]:
                left,right=group[before],group[after]
                if (left['train_rows'],left['test_rows'],left['test_start'])!=(right['train_rows'],right['test_rows'],right['test_start']):
                    raise ValueError('Incremental comparison requires identical evaluation samples')
                delta=left['mae']-right['mae']
                increments.append({'phase':phase,'split':split,'baseline_method':before,'augmented_method':after,
                    'added_features':added,'baseline_mae':left['mae'],'augmented_mae':right['mae'],
                    'mae_reduction':delta,'relative_mae_reduction_pct':100*delta/left['mae'] if left['mae'] else None,
                    'improved':delta>0,'train_rows':left['train_rows'],'test_rows':left['test_rows'],
                    'interpretation':'Same Poisson model family and fixed hyperparameters; descriptive feature ablation, not causal attribution or significance.'})
    write_csv(dest/'同模型特征增量比较.csv',increments)
    summary={'version':directory.name,'counts':read_json(directory/'manifest.json')['counts'],
        'core7_events':sum(e['source'] in {'CHN','USA','JPN','KOR','AUS','CAN','MEX'} and e['target'] in {'CHN','USA','JPN','KOR','AUS','CAN','MEX'} and e['source']!=e['target'] for e in events),
        'frozen_topic_articles':len(rows),'clean_statistic_articles':len(clean),'quality_excluded_from_topics':len(rows)-len(clean),
        'reviewed_topic_methods':overview,'text_review_fields':evaluation,'stance_case_count':len(cases),
        'stance_cases':dict(stance),'sentiment_case_count':len(sentiments),'sentiment_cases':dict(emotion),
        'count_forecast_comparisons':comparisons,'same_model_feature_increments':increments,
        'corpus_scope':read_json(directory/'manifest.json').get('source_coverage'),
        'topic_scope':'full-corpus refit; displayed historical review scores do not evaluate the refitted clusters' if full else 'legacy',
        'review_source':'AI辅助审核，作为课程项目评价依据',
        'scope':'立场与情感结论限定已阅读案例；原全量原型输出供参考。未知不强行填充。',
        'candidate_dispositions':read_json(directory/'coursework_dispositions.json')['candidate_dispositions']}
    write_json(dest/'summary.json',summary)
    charts(dest,count_metrics,overview,stance,comparisons,directory)
    fragments=['<h1>课程大作业分析结果</h1><p>数据版本 '+directory.name+'</p>',
        '<p>主题统计提供原始分配和审核后清洁子集两套结果；立场结论采用已直接阅读的'+str(len(cases))+'个案例。</p>']
    for image in ['topic_review.png','count_mae.png','forecast_curve.png','stance_cases.png']:
        fragments.append('<img style="max-width:100%" src="'+image+'">')
    fragments+=['<h2>主题简介与原文依据</h2>']
    for t in topic_articles:
        fragments+=['<details><summary>'+html.escape(METHODS[t['method']]+' '+t['label'])+'</summary><p>'+html.escape(t['summary'])+'</p>']
        for ex in t['examples']:fragments+=['<blockquote>'+html.escape(ex['quote'])+'</blockquote><p>'+html.escape(ex['title'])+'</p>']
        fragments+=['</details>']
    (dest/'index.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>课程分析结果</title><style>body{max-width:1050px;margin:30px auto;padding:25px;font:16px/1.8 sans-serif}blockquote{border-left:3px solid #387b88;padding-left:18px}summary{cursor:pointer}</style>'+''.join(fragments),encoding='utf-8')
    return summary


def charts(dest,metrics,overview,stance,comparisons,directory):
    plt.rcParams.update({'font.sans-serif':['Microsoft YaHei','SimHei','DejaVu Sans'],'axes.unicode_minus':False,'font.size':11})
    fig,ax=plt.subplots(figsize=(10,4.6));left=np.zeros(len(overview))
    for key,label,color in [('supported','支持','#28798a'),('partial','部分支持','#e3b354'),('unsupported','不支持','#b85d58'),('unassigned','未分配','#b6bec8')]:
        values=np.array([r[key] for r in overview]);ax.barh([r['method_zh'] for r in overview],values,left=left,label=label,color=color);left+=values
    ax.set(xlabel='历史样本审核数量，每种方法60篇',title='原1,800篇版本主题审核（不评价全量重训结果）');ax.legend(ncol=4,loc='upper center',bbox_to_anchor=(.5,1.18));fig.tight_layout();fig.savefig(dest/'topic_review.png',dpi=160);plt.close(fig)
    methods=['training_mean','trailing_90d','poisson_event_lags','poisson_news','poisson_reliable_signals','poisson_structured_signals','poisson_semantic_signals']
    fig,axes=plt.subplots(1,3,figsize=(13,4.8),sharey=False)
    for ax,phase in zip(axes,PHASES):
        matrix=np.array([[next(r['mae'] for r in metrics if r['phase']==phase and r['split']==split and r['method']==m) for split in ['validation','historical_test','latest_period_diagnostic']] for m in methods])
        ax.imshow(matrix,cmap='YlGnBu',aspect='auto');ax.set_title(PHASES[phase]);ax.set_xticks(range(3),['2023','2024—25','2026']);ax.set_yticks(range(len(methods)),['训练均值','90天频率','事件滞后','加入新闻量','较可靠动作','全部抽取信号','加入语义信号'])
        for i in range(len(methods)):
            for j in range(3):ax.text(j,i,f'{matrix[i,j]:.3f}',ha='center',va='center',color='black' if matrix[i,j]<matrix.max()*.6 else 'white')
    fig.suptitle('未来30天语料收录数量预测 MAE越低越好');fig.tight_layout();fig.savefig(dest/'count_mae.png',dpi=160);plt.close(fig)
    forecasts=load_csv(directory/'count_forecast/预测明细.csv')
    selected=[r for r in forecasts if r['source']=='USA' and r['target']=='CHN' and r['phase']=='new_or_upgrade' and r['split']=='latest_period_diagnostic']
    fig,ax=plt.subplots(figsize=(10,4.4))
    for method,label in [('trailing_90d','90天频率'),('poisson_structured_signals','加入抽取信号')]:
        rr=sorted([r for r in selected if r['method']==method],key=lambda r:r['as_of_date']);x=np.arange(len(rr));ax.plot(x,[float(r['expected_observed_count']) for r in rr],label=label,lw=2)
        if method=='trailing_90d':
            ax.plot(x,[float(r['observed_count']) for r in rr],label='窗口内实际收录',lw=1.5,color='#333333');ticks=list(range(0,len(rr),max(1,len(rr)//5)));ax.set_xticks(ticks,[rr[i]['as_of_date'][5:] for i in ticks])
    ax.set(title='美国对中国 2026年新增或升级事件收录数量诊断',xlabel='周度预测起点，未来30天窗口互有重叠',ylabel='当前语料中的事件数量');ax.legend();fig.tight_layout();fig.savefig(dest/'forecast_curve.png',dpi=160);plt.close(fig)
    fig,ax=plt.subplots(figsize=(9,4.2));keys=list(stance);ax.bar([LABELS[k] for k in keys],[stance[k] for k in keys],color='#28798a');ax.set(title=f'直接阅读的{sum(stance.values())}个动作立场案例',ylabel='案例数，不能外推为国家总体比例');fig.tight_layout();fig.savefig(dest/'stance_cases.png',dpi=160);plt.close(fig)


if __name__=='__main__':print(run()['counts'])
