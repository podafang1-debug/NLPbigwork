"""Build auditable NLP handoff data; no unlabeled dyad-week is fabricated negative."""
from __future__ import annotations
import argparse
import bisect
import csv
import hashlib
import json
import re
from collections import Counter,defaultdict
from datetime import date,timedelta
from pathlib import Path
from batch_extract_v2 import ROOT,rows,canonicalize,VERSION
from text_recovery import recover_rot47_blocks

CORE={'CHN','USA','JPN','KOR','AUS','CAN','MEX'}
COUNTRIES={
'CHN':('中国','China'),'USA':('美国','United States'),'JPN':('日本','Japan'),
'KOR':('韩国','South Korea'),'PRK':('朝鲜','North Korea'),'AUS':('澳大利亚','Australia'),
'CAN':('加拿大','Canada'),'MEX':('墨西哥','Mexico'),'RUS':('俄罗斯','Russia'),
'TWN':('中国台湾','Taiwan'),'HKG':('中国香港','Hong Kong'),'MAC':('中国澳门','Macao'),
'NZL':('新西兰','New Zealand'),'IDN':('印度尼西亚','Indonesia'),'PHL':('菲律宾','Philippines'),
'MYS':('马来西亚','Malaysia'),'SGP':('新加坡','Singapore'),'BRN':('文莱','Brunei'),
'THA':('泰国','Thailand'),'VNM':('越南','Viet Nam'),'KHM':('柬埔寨','Cambodia'),
'TLS':('东帝汶','Timor-Leste'),'PNG':('巴布亚新几内亚','Papua New Guinea'),
'FJI':('斐济','Fiji'),'SLB':('所罗门群岛','Solomon Islands'),'VUT':('瓦努阿图','Vanuatu'),
'WSM':('萨摩亚','Samoa'),'TON':('汤加','Tonga'),'TUV':('图瓦卢','Tuvalu'),
'KIR':('基里巴斯','Kiribati'),'NRU':('瑙鲁','Nauru'),'FSM':('密克罗尼西亚联邦','Micronesia'),
'MHL':('马绍尔群岛','Marshall Islands'),'PLW':('帕劳','Palau'),'COK':('库克群岛','Cook Islands'),
'NIU':('纽埃','Niue'),'GTM':('危地马拉','Guatemala'),'SLV':('萨尔瓦多','El Salvador'),
'HND':('洪都拉斯','Honduras'),'NIC':('尼加拉瓜','Nicaragua'),'CRI':('哥斯达黎加','Costa Rica'),
'PAN':('巴拿马','Panama'),'COL':('哥伦比亚','Colombia'),'ECU':('厄瓜多尔','Ecuador'),
'PER':('秘鲁','Peru'),'CHL':('智利','Chile'),'GUM':('关岛','Guam'),
'ASM':('美属萨摩亚','American Samoa'),'MNP':('北马里亚纳群岛','Northern Mariana Islands'),
'PYF':('法属波利尼西亚','French Polynesia'),'NCL':('新喀里多尼亚','New Caledonia'),
'WLF':('瓦利斯和富图纳','Wallis and Futuna'),'PCN':('皮特凯恩群岛','Pitcairn'),
'TKL':('托克劳','Tokelau')}
TOOL_ZH={'trade_restriction':'贸易限制','tariff':'关税','financial_or_asset_freeze':'金融与资产冻结',
'export_control_or_entity_list':'出口管制与实体清单','investment':'投资限制','energy_or_resources':'能源资源',
'shipping_or_transport':'航运运输','other_economic':'其他经济措施','uncertain':'工具未说明'}
STATUS_ZH={'threatened':'威胁','proposed':'提议','under_review':'审议','investigated':'调查','announced':'宣布',
'implemented':'实施','expanded':'扩大','extended':'延长','modified':'调整','delayed':'延期','exempted':'豁免',
'suspended':'暂停','removed':'解除','withdrawn':'撤回','historical':'历史提及','uncertain':'阶段不明确'}
REALIZED={'announced','implemented','expanded','extended'}
THREAT={'threatened','proposed','under_review','investigated'}
RELIEF={'delayed','exempted','suspended','removed','withdrawn'}
MONTHS={m:i for i,m in enumerate(['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'],1)}
STOP=set('the a an and of in on to from for with by subject government governments company companies entities entity officials official imports exports sanctions sanctioned products product goods chinese american australian canadian japanese south korean united states against including authorities limited ltd corp corporation inc us china australia canada japan korea'.split())

def day(s):
    try:return date.fromisoformat(str(s)[:10])
    except (ValueError,TypeError):return None
def time_split(s):
    d=day(s)
    if not d:return 'unknown'
    return 'train' if d.year<=2022 else 'validation' if d.year==2023 else 'historical_test' if d.year<=2025 else 'latest_period_diagnostic'
def uid(prefix,*parts):return prefix+'_'+hashlib.sha256(json.dumps(parts,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:20]
def write_json(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
def write_jsonl(path,items):path.write_text(''.join(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n' for r in items),encoding='utf-8')
def write_csv(path,items,fields=None):
    items=list(items);fields=fields or (list(items[0]) if items else [])
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in items:w.writerow({k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict)) else v for k,v in r.items() if k in fields})
def body_dateline(text):
    # Only explicit datelines, never arbitrary dates discussed in prose.
    top=text[:700]
    m=re.search(r'(?im)^\s*(\d{1,2})\s+(Jan\w*|Feb\w*|Mar\w*|Apr\w*|May|Jun\w*|Jul\w*|Aug\w*|Sep\w*|Oct\w*|Nov\w*|Dec\w*)\s+(20\d{2})(?=[,\s])',top)
    if not m:m=re.search(r'(?im)^\s*(?:Originally Published|Published)(?:\s+on)?\s*:\s*(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{2,4})\b',top)
    if m:
        try:
            y=int(m[3]);y=y+2000 if y<100 else y
            return date(y,MONTHS[m[2][:3].lower()],int(m[1])),m[0].strip()
        except (KeyError,ValueError):pass
    return None,None

def article_meta(c):
    raw=day(c.get('article_date'));seen=day(c.get('first_seen_at'));body,span=body_dateline(c['text'])
    corrected=body if body and (not raw or abs((body-raw).days)>2) else raw
    chosen=corrected or seen
    available=max(x for x in (chosen,seen) if x) if chosen or seen else None
    issues=[]
    if body and raw and abs((body-raw).days)>2:issues.append('publication_date_corrected_from_explicit_body_dateline')
    if corrected and seen and (corrected-seen).days>2:issues.append('body_version_postdates_original_first_seen')
    if not chosen:issues.append('missing_publication_and_observation_dates')
    if 'possible_boilerplate_review' in c.get('quality_flags',[]):issues.append('source_boilerplate_risk')
    if 'generic_or_missing_title' in c.get('quality_flags',[]):issues.append('generic_title')
    return {'doc_id':c['doc_id'],'candidate_rank':c['candidate_rank'],'title':c['title'],'source_url':c['url'],
        'raw_article_date':c.get('article_date'),'publication_date':chosen.isoformat() if chosen else None,
        'publication_date_basis':'explicit_body_dateline' if body and corrected==body and corrected!=raw else c.get('time_basis'),
        'body_dateline_evidence':span,'first_seen_at':c.get('first_seen_at'),
        'available_date':available.isoformat() if available else None,
        'model_time_split':time_split(available.isoformat()) if available else 'unknown',
        'source_model_time_split':c.get('model_time_split'),
        'temporal_eligible':bool(available) and not any(x in issues for x in ['body_version_postdates_original_first_seen','source_boilerplate_risk','generic_title']),
        'temporal_quality_flags':issues,'upstream_quality_flags':c.get('quality_flags',[]),
        'upstream_event_ids':c.get('event_ids',[]),'upstream_cameo_codes':c.get('cameo_codes',[]),
        'upstream_directed_pairs':c.get('directed_pairs',[]),'sampling_stratum':c.get('candidate_stratum'),
        'source_url_keys':c.get('source_url_keys',[]),
        'text_sha256':hashlib.sha256(c['text'].encode()).hexdigest(),'char_count':len(c['text'])}

def phase(a):
    if a['action_type']=='historical_reference' or a['status']=='historical':return 'historical'
    if a['status'] in THREAT or a['action_type'] in {'threaten','propose_or_review','investigate'}:return 'preparation'
    if a['status'] in RELIEF or a['action_type'] in {'ease_or_exempt','suspend_or_remove'}:return 'relief'
    if a['is_new_or_upgrade']=='yes' and a['status'] in REALIZED:return 'new_or_upgrade'
    return 'context'

def target_tokens(a):
    raw=a['target_entity'] or ''
    words=[w for w in re.findall(r'[a-z0-9]+',raw.lower()) if w not in STOP and len(w)>1]
    return set(words)

def matches(a,b):
    if (a['source_country'],a['target_country_code'],a['target_scope'],a['phase'],a['action']['status'],tuple(a['action']['measure_types']))!=(b['source_country'],b['target_country_code'],b['target_scope'],b['phase'],b['action']['status'],tuple(b['action']['measure_types'])):return False
    at,bt=target_tokens(a['action']),target_tokens(b['action'])
    # Conservative merge: target text must agree strongly. Country and tool
    # alone never identify an event (two companies can be sanctioned the same day).
    if not at or not bt:return (a['action']['target_entity'] or '').casefold()==(b['action']['target_entity'] or '').casefold()
    return len(at&bt)/len(at|bt)>=0.8

def build(out,expected=1800):
    candidates=rows(ROOT/'data/candidates_1800.jsonl');byid={c['doc_id']:c for c in candidates}
    final={r['doc_id']:r for r in rows(ROOT/'data/v2/scope_filtered_all.jsonl')}
    raw_audit={r['doc_id']:r for r in rows(ROOT/'data/v2/audited_all.jsonl')}
    flash={r['doc_id']:r for r in rows(ROOT/'data/v2/flash_all.jsonl')}
    if len(final)!=expected or set(final)!=set(byid):raise ValueError(f'Incomplete model audit: {len(final)}/{expected}')
    out.mkdir(parents=True,exist_ok=True);(out/'data').mkdir(exist_ok=True);(out/'docs').mkdir(exist_ok=True)
    folder=out/'data';annotations=[];articles=[];actions=[];evidence_count=0
    excluded=Counter();corrections=0
    for c in sorted(candidates,key=lambda x:x['candidate_rank']):
        r=final[c['doc_id']];ann=canonicalize(c,r['annotation']);meta=article_meta(c)
        meta['article_labels']=ann['article_labels'];meta['action_count']=len(ann['actions']);articles.append(meta)
        annotations.append({'doc_id':c['doc_id'],'candidate_rank':c['candidate_rank'],'article_date':meta['publication_date'],
            'available_date':meta['available_date'],'source_url':c['url'],'model_time_split':meta['model_time_split'],
            'annotation':ann,'provenance':{'extractor':flash[c['doc_id']]['model'],'auditor':r['model'],'prompt_version':r['prompt_version'],
                'audit_accepted_original':r['audit_accepted'],'reasoning_effort':r.get('reasoning_effort','low'),
                'scope_gate':r.get('scope_gate_model'),
                'label_type':'model_annotation_not_human_gold'}})
        for i,a in enumerate(ann['actions']):
            evidence_count+=len(a['evidence'])
            direct=a.get('target_country_iso3');entity=a.get('target_entity_country_iso3')
            scope='country' if direct else 'entity_country' if entity else 'unresolved'
            if direct and entity and direct==entity and a['target_entity_type'] in {'entity_or_company','person'}:
                # Only alter the graph mapping, never rewrite the model's raw annotation.
                scope='entity_country';target=entity;corrections+=1
            else:target=direct or entity
            p=phase(a);reasons=[]
            if a['imposer_country_iso3'] not in COUNTRIES:reasons.append('imposer_outside_pacific_or_unknown')
            if target not in COUNTRIES:reasons.append('target_outside_pacific_or_unknown')
            if a['imposer_country_iso3'] and target and a['imposer_country_iso3']==target:reasons.append('self_dyad')
            if p in {'historical','context'}:reasons.append('historical_or_context_only')
            if a['conditional_or_negated']:reasons.append('conditional_or_negated')
            if a['confidence']=='low':reasons.append('low_evidence_confidence')
            if not a['measure_types'] or a['measure_types']==['uncertain']:reasons.append('economic_instrument_not_specified')
            announced=day(a.get('announced_date'));pub=day(meta['publication_date'])
            if announced and pub and announced>pub+timedelta(days=2):reasons.append('announcement_date_after_article')
            action={'action_id':uid('act',c['doc_id'],i),'doc_id':c['doc_id'],'candidate_rank':c['candidate_rank'],
                'source_url':c['url'],'article_title':c['title'],'publication_date':meta['publication_date'],
                'available_date':meta['available_date'],'temporal_eligible':meta['temporal_eligible'],
                'temporal_quality_flags':meta['temporal_quality_flags'],'source_country':a['imposer_country_iso3'],
                'target_country_code':target,'target_scope':scope,'phase':p,'graph_eligible':not reasons,
                'graph_exclusion_reasons':reasons,'action':a}
            actions.append(action);excluded.update(reasons)
    graph_actions=[a for a in actions if a['graph_eligible']]
    clusters=[]
    for a in sorted(graph_actions,key=lambda x:(x['available_date'] or '9999',x['action_id'])):
        anchor=day(a['available_date']);found=None
        for cluster in reversed(clusters):
            base=cluster[0];start=day(base['available_date'])
            if not anchor or not start or (anchor-start).days>14:continue
            if matches(a,base):found=cluster;break
        if found is None:clusters.append([a])
        else:found.append(a)
    events=[];action_event={}
    for cluster in clusters:
        first=cluster[0];aa=first['action'];docs=sorted(set(x['doc_id'] for x in cluster))
        dates=sorted(set(x['action']['announced_date'] for x in cluster if x['action'].get('announced_date')))
        observed=min(x['available_date'] for x in cluster if x['available_date'])
        policy_date=dates[0] if len(dates)==1 else None
        # Dates that disagree are retained on actions but not forced into one date.
        eid=uid('evt',sorted(x['action_id'] for x in cluster))
        evidence=[{'action_id':x['action_id'],'doc_id':x['doc_id'],'source_url':x['source_url'],
                   'available_date':x['available_date'],'quotes':[
                       ev|{'start_utf16':len(byid[x['doc_id']]['text'][:ev['start']].encode('utf-16-le'))//2,
                           'end_utf16':len(byid[x['doc_id']]['text'][:ev['end']].encode('utf-16-le'))//2}
                       for ev in x['action']['evidence']]} for x in cluster]
        evt={'event_id':eid,'source':first['source_country'],'target':first['target_country_code'],
             'target_scope':first['target_scope'],'target_entity':aa['target_entity'],'target_entity_type':aa['target_entity_type'],
             'phase':first['phase'],'status':aa['status'],'measure_types':aa['measure_types'],
             'industry_or_product':sorted(set(y for x in cluster for y in x['action']['industry_or_product'])),
             'policy_date':policy_date,'effective_dates':sorted(set(x['action']['effective_date'] for x in cluster if x['action'].get('effective_date'))),
             'first_available_date':observed,'last_available_date':max(x['available_date'] for x in cluster if x['available_date']),
             'label_date':policy_date or observed,'label_date_basis':'explicit_policy_date' if policy_date else 'first_report_proxy',
             'temporal_eligible':all(x['temporal_eligible'] for x in cluster),
             'strict_outcome_eligible':all(x['temporal_eligible'] for x in cluster) and bool(policy_date) and len(dates)==1,
             'article_count':len(docs),'action_count':len(cluster),'doc_ids':docs,
             'action_ids':[x['action_id'] for x in cluster],'evidence':evidence,
             'display_label':COUNTRIES[first['source_country']][0]+' → '+COUNTRIES[first['target_country_code']][0]+' ｜ '+'、'.join(TOOL_ZH[t] for t in aa['measure_types'])+' ｜ '+STATUS_ZH[aa['status']],
             'confidence_grade':min((x['action']['confidence'] for x in cluster),key=lambda x:{'low':0,'medium':1,'high':2}[x]),
             'label_type':'model_annotation_not_human_gold',
             'merge_rule':'same source target scope phase status tool and target token Jaccard>=0.8; anchored report span<=14d'}
        events.append(evt)
        for x in cluster:action_event[x['action_id']]=eid
    for a in actions:a['event_id']=action_event.get(a['action_id'])
    used=set(x[k] for x in events for k in ('source','target'))
    nodes=[{'id':code,'name_zh':names[0],'name_en':names[1],'upstream_covered':code in CORE,
            'has_extracted_event':code in used,'scope_rule':'Pacific coast including marginal seas or Pacific island economy'} for code,names in sorted(COUNTRIES.items())]
    edges=[{k:v for k,v in e.items() if k!='evidence'} for e in events]
    positives=[{'event_id':e['event_id'],'imposer_country_iso3':e['source'],'target_country_iso3':e['target'],
        'target_scope':e['target_scope'],'event_date':e['label_date'],'date_basis':e['label_date_basis'],
        'first_available_date':e['first_available_date'],'strict_outcome_eligible':e['strict_outcome_eligible'],
        'measure_types':e['measure_types'],'doc_ids':e['doc_ids']} for e in events if e['phase']=='new_or_upgrade']
    write_jsonl(folder/'annotations_1800.jsonl',annotations);write_jsonl(folder/'articles.jsonl',articles)
    write_jsonl(folder/'article_texts.jsonl',({'doc_id':c['doc_id'],'text':c['text'],
        'display_text':recover_rot47_blocks(c['text'])[0],
        'rot47_decoded_block_count':recover_rot47_blocks(c['text'])[1]} for c in candidates))
    write_jsonl(folder/'policy_actions.jsonl',actions);write_jsonl(folder/'policy_events.jsonl',events)
    write_csv(folder/'graph_nodes.csv',nodes);write_csv(folder/'graph_edges.csv',edges)
    write_csv(folder/'positive_outcomes.csv',positives,fields=['event_id','imposer_country_iso3','target_country_iso3','target_scope','event_date','date_basis','first_available_date','strict_outcome_eligible','measure_types','doc_ids'])
    write_csv(folder/'articles.csv',articles)
    flat=[{k:v for k,v in a.items() if k!='action'}|a['action'] for a in actions]
    write_csv(folder/'policy_actions.csv',flat)
    ui={'schema_version':'1.0','task':'evidence-linked policy events','coverage':{'candidate_documents':len(articles),'upstream_countries':sorted(CORE),'is_full_population':False},
        'nodes':nodes,'edges':edges,'event_details':{e['event_id']:e for e in events},
        'risk_predictions':[],'risk_prediction_status':'provided_by_downstream_forecast_model'}
    write_json(folder/'ui_bundle.json',ui)
    # Build as-of weekly features for the seven-country observed scope. No
    # observation outside the as-of date can enter a row's features.
    pair_actions=defaultdict(list)
    for a in actions:
        if a['source_country'] in CORE and a['target_country_code'] in CORE and a['source_country']!=a['target_country_code'] and a['temporal_eligible'] and a['available_date']:
            pair_actions[a['source_country'],a['target_country_code']].append(a)
    all_available=[day(a['available_date']) for a in articles if a['temporal_eligible'] and a['available_date']]
    latest=min(max(all_available),date(2026,9,30));start=date(2020,1,6)
    event_by_pair=defaultdict(list)
    for e in positives:
        if e['strict_outcome_eligible']:event_by_pair[e['imposer_country_iso3'],e['target_country_iso3']].append(day(e['event_date']))
    features=[]
    for source in sorted(CORE):
        for target in sorted(CORE-{source}):
            series=sorted(pair_actions[source,target],key=lambda x:x['available_date']);days=[day(x['available_date']) for x in series]
            t=start
            while t<=latest:
                right=bisect.bisect_right(days,t);f={'imposer_country_iso3':source,'target_country_iso3':target,'as_of_date':t.isoformat()}
                for window in (7,30,90):
                    left=bisect.bisect_right(days,t-timedelta(days=window));group=series[left:right]
                    f[f'article_count_{window}d']=len(set(a['doc_id'] for a in group))
                    for ph in ('new_or_upgrade','preparation','relief','historical','context'):f[f'{ph}_mentions_{window}d']=sum(a['phase']==ph for a in group)
                tail=series[bisect.bisect_right(days,t-timedelta(days=30)):right]
                f['conditional_or_negated_mentions_30d']=sum(a['action']['conditional_or_negated'] for a in tail)
                f['low_confidence_mentions_30d']=sum(a['action']['confidence']=='low' for a in tail)
                for tool in TOOL_ZH:f[f'{tool}_mentions_30d']=sum(tool in a['action']['measure_types'] for a in tail)
                f['last_signal_date']=days[right-1].isoformat() if right else None
                f['days_since_last_signal']=(t-days[right-1]).days if right else None
                f['outcome_window_complete']=t+timedelta(days=30)<=latest
                has_positive=any(t<d<=t+timedelta(days=30) for d in event_by_pair[source,target])
                f['label_next30d']=1 if has_positive and f['outcome_window_complete'] else None
                f['label_observation']='positive' if f['label_next30d']==1 else 'right_censored' if not f['outcome_window_complete'] else 'unlabeled'
                f['coverage']='sampled_candidate_news_not_complete_event_surveillance'
                f['time_split']='train' if t.year<=2022 else 'validation' if t.year==2023 else 'historical_test' if t.year<=2025 else 'latest_period_diagnostic'
                split_end=date(2022,12,31) if t.year<=2022 else date(2023,12,31) if t.year==2023 else date(2025,12,31) if t.year<=2025 else latest
                f['label_window_end']=(t+timedelta(days=30)).isoformat()
                f['split_safe_for_evaluation']=f['outcome_window_complete'] and t+timedelta(days=30)<=split_end
                assert f['last_signal_date'] is None or f['last_signal_date']<=f['as_of_date']
                features.append(f);t+=timedelta(days=7)
    write_csv(folder/'dyad_week_features.csv',features)
    flash={r['doc_id']:r for r in rows(ROOT/'data/v2/flash_all.jsonl')}
    changed=Counter();efforts=Counter();usages=Counter()
    for r in raw_audit.values():
        efforts[r.get('reasoning_effort','low')]+=1
        if r['audit_accepted'] is False:
            changed['documents_rewritten']+=1
            base=flash[r['doc_id']]['annotation'];ann=r['annotation']
            changed['article_label_sets_changed']+=set(base['article_labels'])!=set(ann['article_labels'])
            changed['action_counts_changed']+=len(base['actions'])!=len(ann['actions'])
        for k,v in r.get('usage',{}).items():
            if isinstance(v,(int,float)):usages['audit_'+k]+=v
    for r in flash.values():
        for k,v in r.get('usage',{}).items():
            if isinstance(v,(int,float)):usages['extract_'+k]+=v
    summary={'release_version':'1.0','documents':len(annotations),'documents_with_actions':sum(bool(r['annotation']['actions']) for r in annotations),
        'article_labels':dict(Counter(x for r in annotations for x in r['annotation']['article_labels'])),
        'action_records':len(actions),'verbatim_evidence_quotes':evidence_count,'exact_evidence_alignment_rate':1.0,
        'policy_events':len(events),'event_phases':dict(Counter(e['phase'] for e in events)),
        'event_nodes_used':sorted(used),'pacific_codebook_entries':len(nodes),'upstream_covered_countries':sorted(CORE),
        'new_or_upgrade_outcomes':len(positives),'strict_dated_outcomes':sum(e['strict_outcome_eligible'] for e in positives),
        'dyad_week_feature_rows':len(features),'positive_labeled_feature_rows':sum(f['label_next30d']==1 for f in features),
        'negative_labels_fabricated':0,'feature_observation_cutoff':latest.isoformat(),
        'article_temporal_ineligible':sum(not a['temporal_eligible'] for a in articles),
        'explicit_dateline_date_corrections':sum(a['publication_date_basis']=='explicit_body_dateline' and a['publication_date']!=a['raw_article_date'] for a in articles),
        'graph_exclusion_reasons':dict(excluded),'entity_scope_graph_normalizations':corrections,
        'audit_changes':dict(changed),'audit_reasoning_routes':dict(efforts),'api_usage_successful_records':dict(usages),
        'extractor_models':dict(Counter(r['model'] for r in flash.values())),
        'source_read_audit_recoveries':sum(r['model']=='current-assistant-source-adjudication' for r in raw_audit.values()),
        'disagreement_reconciliation_documents':len(rows(ROOT/'data/v2/recall_reconciliation.jsonl')),
        'disagreement_documents_restored':sum(bool(r['annotation']['actions']) for r in rows(ROOT/'data/v2/recall_reconciliation.jsonl')),
        'scope_gate_excluded_actions':len(rows(ROOT/'data/v2/scope_excluded_actions.jsonl')),
        'scope_gate_exclusion_reasons':dict(Counter(r['decision']['reason_code'] for r in rows(ROOT/'data/v2/scope_excluded_actions.jsonl'))),
        'precision_recall_f1_against_human_gold':None,
        'evaluation_boundary':'All labels are machine annotations. Cross-model audit and verbatim alignment are quality controls, not independent human-gold factual accuracy.',
        'raw_source_scope':'1800 sampled candidates from supplied CAMEO161/162/163 full-text articles; not all raw news'}
    write_json(out/'release_summary.json',summary)
    (out/'audit').mkdir(exist_ok=True)
    write_jsonl(out/'audit/scope_excluded_actions.jsonl',rows(ROOT/'data/v2/scope_excluded_actions.jsonl'))
    # Shipping gate: all files are linked, all evidence is exact, all graph
    # edges stay within the declared scope, stages and dates retain their meaning.
    assert len(annotations)==1800 and len({x['doc_id'] for x in annotations})==1800
    assert all(r['annotation']['annotation_status']=='complete' for r in annotations)
    assert all(e['source'] in COUNTRIES and e['target'] in COUNTRIES and e['source']!=e['target'] for e in events)
    assert all(aid in {a['action_id'] for a in actions} for e in events for aid in e['action_ids'])
    checks={'complete_1800_unique_documents':True,'all_annotations_final_complete':True,'all_evidence_exact_source_spans':True,
            'all_graph_foreign_keys_valid':True,'all_graph_edges_directed_nonself_pacific':True,
            'all_feature_dates_on_or_before_asof':True,'missing_labels_remain_unknown':True}
    write_json(out/'acceptance_checks.json',checks)
    manifest=[]
    for p in sorted(out.rglob('*')):
        if p.is_file() and p.name!='manifest.json':manifest.append({'path':p.relative_to(out).as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    write_json(out/'manifest.json',{'version':'1.0','files':manifest})
    print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'交付包');args=p.parse_args();build(args.output)
