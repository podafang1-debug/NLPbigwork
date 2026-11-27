"""Single offline review workspace and validated one-file import for all 456 tasks."""
import argparse
import json
from collections import Counter
from pathlib import Path

from topic_analysis.common import ROOT, digest, read_json, read_jsonl, write_csv, write_json
from .attitudes import OUT
from .human_review import load_csv

GROUPS = {
    'upstream': ('原文质量与真实性', ROOT/'02_文本分析/分析结果/上游接入核验/review20/人工核验填写.csv', 'sample_id',
                 ['is_policy_related','cameo_matches_text','direction_correct','stage_correct','evidence_quote','notes']),
    'text': ('情感、立场与强度', OUT/'human_review/文本任务人工填写.csv', 'task_id',
             ['sentiment','stance','strength_level','authentic_economic_action','direction_correct','phase_correct',
              'missed_action_in_article','missed_action_evidence','text_quality_ok','evidence_quote','notes']),
    'forecast': ('预测窗口', OUT/'human_review/预测窗口人工填写.csv', 'task_id',
                 ['event_label','coverage_complete','source_scope_id','source_urls','event_date','evidence_quote','coverage_notes']),
    'topic': ('主题盲评', ROOT/'02_文本分析/分析结果/主题分析_全量/review/ratings_template.csv', 'blind_id',
              ['membership_correct_1_to_5','important_topic_omitted_yes_no','label_specificity_1_to_5',
               'evidence_supported_yes_no','context_lost_yes_no','error_type','notes']),
}

LABELS = {
    'is_policy_related':'存在具体政府对外经济政策信号（含历史、准备、解除）',
    'cameo_matches_text':'CAMEO与原文含义相符','direction_correct':'施受方向正确','stage_correct':'阶段正确',
    'evidence_quote':'逐字原文依据','notes':'备注','sentiment':'整篇情感','stance':'对所示动作的引述立场',
    'strength_level':'form_v1工具形式分级','authentic_economic_action':'所示动作属于政府对外经济措施',
    'phase_correct':'动作阶段正确','missed_action_in_article':'全文存在遗漏动作','missed_action_evidence':'遗漏动作原文',
    'text_quality_ok':'正文质量可用','event_label':'窗口内新增/升级事件（1有、0无、uncertain不确定）',
    'coverage_complete':'已完成指定渠道的整段窗口核查','source_scope_id':'渠道口径编号',
    'source_urls':'官方证据链接（多条用 | 分隔）','event_date':'首次公开宣布日期','coverage_notes':'覆盖核查说明',
    'membership_correct_1_to_5':'主题归属正确性（1至5）','important_topic_omitted_yes_no':'遗漏重要主题',
    'label_specificity_1_to_5':'主题名称具体性（1至5）','evidence_supported_yes_no':'原文支持主题',
    'context_lost_yes_no':'存在上下文丢失','error_type':'错误类型',
}


def choices(field):
    if field=='sentiment': return ['negative','neutral','positive','mixed','uncertain']
    if field=='stance': return ['support','oppose','descriptive','mixed','uncertain']
    if field=='strength_level': return ['1','2','3','uncertain']
    if field=='event_label': return ['1','0','uncertain']
    if field.endswith('_1_to_5'): return ['1','2','3','4','5']
    if field in {'is_policy_related','cameo_matches_text','direction_correct','stage_correct',
                 'authentic_economic_action','phase_correct','missed_action_in_article','text_quality_ok'}:
        return ['yes','no','uncertain']
    if field in {'coverage_complete','important_topic_omitted_yes_no','evidence_supported_yes_no','context_lost_yes_no'}:
        return ['yes','no']
    return None


def workspace():
    data=ROOT/'02_文本分析/原始抽取/交付包/data'
    texts={r['doc_id']:r.get('display_text') or r['text'] for r in read_jsonl(data/'article_texts.jsonl')}
    rawtexts={r['doc_id']:r['text'] for r in read_jsonl(data/'article_texts.jsonl')}
    articles={r['doc_id']:r for r in read_jsonl(data/'articles.jsonl')}
    actions={r['action_id']:r for r in read_jsonl(data/'policy_actions.jsonl')}
    upstream={r['sample_id']:r for r in read_jsonl(ROOT/'02_文本分析/分析结果/上游接入核验/review20/随机20篇原文.jsonl')}
    upstream_suggestions={r['sample_id']:r for r in read_jsonl(OUT/'assistant_review20/助手预标注.jsonl')}
    attitude={r['task_id']:r for r in load_csv(OUT/'human_review/PRIVATE_文本机器建议.csv')}
    window={r['task_id']:r for r in load_csv(OUT/'human_review/PRIVATE_预测窗口已有线索.csv')}
    topics={r['blind_id']:r for r in read_jsonl(ROOT/'02_文本分析/分析结果/主题分析_全量/review/blind_tasks.jsonl')}
    records=[]
    for group,(name,path,key,fields) in GROUPS.items():
        for row in load_csv(path):
            rid=row[key];doc=row.get('doc_id');context={};proposal=None
            if group=='upstream':
                src=upstream[rid];doc='upstream:'+rid;texts[doc]=src['article']['text'];rawtexts[doc]=texts[doc]
                title=src['article']['title'];context={'URL':row['url'],'关联事件':src['linked_events']}
                proposal=upstream_suggestions[rid]
            elif group=='text':
                title=articles[doc]['title'];action=actions[row['action_id']]
                context={k:action[k] for k in ['source_country','target_country_code','target_scope','phase']}
                context['动作证据']=[q['quote'] for q in action['action']['evidence']]
                proposal=attitude[rid]
            elif group=='forecast':
                title=f"{row['source']} → {row['target']}：({row['as_of_date']}, {row['window_end']}]"
                context={'时间划分':row['split'],'政策定义':'首次公开宣布的新增或升级政府经济限制；生效日不能代替宣布日。'}
                proposal=window[rid]
            else:
                title=topics[rid]['title'];context={'待评主题':topics[rid]['proposed_topics'],'分组':row['split']}
            records.append({'uid':group+':'+rid,'group':group,'id':rid,'row':row,'fields':fields,'doc':doc,
                            'title':title,'context':context,'suggestion':proposal,'reviewed':False})
    used={r['doc'] for r in records if r['doc']}
    texts={doc:texts[doc] for doc in sorted(used)}
    rawtexts={doc:rawtexts[doc] for doc in sorted(used)}
    identity=digest({'tasks':[(r['uid'],{k:v for k,v in r['row'].items()
                    if k not in r['fields'] and k not in {'reviewer','reviewer_type','human_reviewed'}},r['context']) for r in records],
                    'sources':{doc:digest(body.encode()) for doc,body in texts.items()}})
    return {'schema_version':1,'task_set_hash':identity,'records':records,'texts':texts,'raw_texts':rawtexts,
            'labels':LABELS,'group_names':{g:r[0] for g,r in GROUPS.items()},
            'choices':{f:choices(f) for r in GROUPS.values() for f in r[3]},
            'scope':read_json(OUT/'human_review/渠道口径.json')}


def check_record(task, submitted, workspace_data, reviewer):
    row=dict(task['row']);allowed=set(task['fields'])
    if not isinstance(submitted.get('reviewed'),bool):raise ValueError('Reviewed flag must be boolean')
    if set(submitted.get('values',{}))-allowed:raise ValueError('Unknown editable field')
    for field,value in submitted.get('values',{}).items():
        if not isinstance(value,str):raise ValueError('Review values must be strings')
        options=choices(field)
        if options and value and value not in options:raise ValueError('Invalid choice: '+field)
        row[field]=value
    if not submitted.get('reviewed'):return None
    if not reviewer.strip():raise ValueError('Reviewer name required')
    group=task['group']
    required={
        'upstream':['is_policy_related','cameo_matches_text','direction_correct','stage_correct','evidence_quote'],
        'text':['sentiment','stance','strength_level','authentic_economic_action','direction_correct','phase_correct',
                'missed_action_in_article','text_quality_ok','evidence_quote'],
        'forecast':['event_label','coverage_notes'],
        'topic':['membership_correct_1_to_5','important_topic_omitted_yes_no','label_specificity_1_to_5',
                 'evidence_supported_yes_no','context_lost_yes_no'],
    }[group]
    if any(not row.get(f,'').strip() for f in required):raise ValueError('Completed task has missing fields: '+task['uid'])
    if group in {'upstream','text'}:
        quote=row['evidence_quote']
        if quote not in workspace_data['texts'][task['doc']] and quote not in workspace_data['raw_texts'][task['doc']]:
            raise ValueError('Evidence is not an exact source quote: '+task['uid'])
    if group=='text' and row['missed_action_in_article']=='yes' and not row['missed_action_evidence']:
        raise ValueError('Missing action needs source evidence')
    if group=='text' and row['missed_action_in_article']=='yes':
        q=row['missed_action_evidence']
        if q not in workspace_data['texts'][task['doc']] and q not in workspace_data['raw_texts'][task['doc']]:
            raise ValueError('Missing-action evidence must be an exact source quote')
    if group=='forecast' and row['event_label'] in {'0','1'}:
        if row['coverage_complete']!='yes' or not row['source_scope_id'] or not row['source_urls']:
            raise ValueError('Predictive event label requires coverage and official sources')
        if row['event_label']=='1' and (not row['evidence_quote'] or not row['as_of_date']<row['event_date']<=row['window_end']):
            raise ValueError('Positive must have a dated quote in the window')
    if group=='upstream':
        row['human_reviewed']='yes'
        row['notes']=(row['notes']+'\n审核人：'+reviewer).strip()
    else:
        row['reviewer']=reviewer
        if 'reviewer_type' in row:row['reviewer_type']='human'
    return row


def import_bundle(path, apply=False):
    current=workspace();bundle=read_json(path)
    if bundle.get('schema_version')!=1 or bundle.get('task_set_hash')!=current['task_set_hash']:
        raise ValueError('Review snapshot mismatch; keep this file and rebuild against current work without overwriting')
    if bundle.get('reviewer_type')!='human':raise ValueError('Only actual user review can be imported as human labels')
    if not isinstance(bundle.get('reviewer'),str) or bundle.get('review_mode') not in {'independent','assisted'}:
        raise ValueError('Invalid reviewer or review mode')
    if bundle.get('suggestions_seen') and bundle['review_mode']=='independent':
        raise ValueError('Review after viewing suggestions must be marked assisted')
    existing={r['uid']:r for r in current['records']};submitted=bundle.get('records',[])
    if len(submitted)!=len(existing) or {r['uid'] for r in submitted}!=set(existing):
        raise ValueError('Bundle must contain all frozen tasks exactly once')
    updates={};reviewer=bundle.get('reviewer','')
    for r in submitted:
        result=check_record(existing[r['uid']],r,current,reviewer)
        if result is not None:
            if bundle.get('review_mode')!='independent':
                if 'notes' in result:result['notes']=(result.get('notes','')+'\n参考建议后的人工复核').strip()
            updates[r['uid']]=result
    scope=bundle.get('scope',current['scope'])
    if not isinstance(scope,dict) or not isinstance(scope.get('complete'),bool):raise ValueError('Invalid source scope')
    if scope.get('complete'):
        from .human_review import validated_panel
        frozen={r['task_id']:r for r in read_jsonl(OUT/'human_review/PRIVATE_窗口抽样权重.jsonl')}
        windows=[v for uid,v in updates.items() if uid.startswith('forecast:')]
        validated_panel(windows,frozen,scope)
    elif any(uid.startswith('forecast:') and r['event_label'] in {'0','1'} for uid,r in updates.items()):
        raise ValueError('Confirm source scope before importing event-positive or event-negative labels')
    result={'total_tasks':len(existing),'reviewed_tasks':len(updates),
            'reviewed_by_group':dict(Counter(uid.split(':')[0] for uid in updates)),
            'applied':apply,'reviewer':reviewer,'review_mode':bundle.get('review_mode')}
    if apply:
        # All records and scope are validated before writing any file. Back up original bytes first.
        backup=OUT/'human_review/导入备份'/digest(bundle)[:16]
        backup.mkdir(parents=True,exist_ok=True)
        for group,(_,csv_path,key,_) in GROUPS.items():
            if not (backup/(group+'.csv')).exists():(backup/(group+'.csv')).write_bytes(csv_path.read_bytes())
            rows=[updates.get(t['uid'],t['row']) for t in current['records'] if t['group']==group]
            write_csv(csv_path,rows)
        scope_path=OUT/'human_review/渠道口径.json'
        if not (backup/'scope.json').exists():(backup/'scope.json').write_bytes(scope_path.read_bytes())
        write_json(scope_path,scope)
        write_json(OUT/'human_review/统一审核导入记录.json',result)
    return result


def build():
    data=workspace()
    # Escape inline JSON delimiters: article text is displayed through textContent, never executable markup.
    encoded=json.dumps(data,ensure_ascii=False).replace('<','\\u003c').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
    template=Path(__file__).with_name('unified_review.html').read_text(encoding='utf-8')
    page=template.replace('__WORKSPACE_JSON__',encoded)
    path=OUT/'全部审核入口.html'
    completed=OUT/'assistant_audit/审核完成状态.json'
    mode='human_review_optional'
    if completed.exists() and read_json(completed).get('all_tasks_reviewed'):
        (OUT/'可选人工复核入口.html').write_text(page,encoding='utf-8')
        path.write_bytes((OUT/'全部审核结果.html').read_bytes())
        mode='assistant_review_complete'
    else:
        path.write_text(page,encoding='utf-8')
    result={'total':len(data['records']),'groups':dict(Counter(r['group'] for r in data['records'])),
            'snapshot':data['task_set_hash'],'page':str(path),'human_reviews_created':0,'mode':mode}
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['build','import']);parser.add_argument('--file');parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if args.command=='import' and not args.file:parser.error('--file is required')
    print(json.dumps(build() if args.command=='build' else import_bundle(Path(args.file),args.apply),ensure_ascii=False,indent=2))
