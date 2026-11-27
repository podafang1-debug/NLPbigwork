"""Apply source-reviewed changes and rebuild a consistent, versioned downstream dataset."""
import bisect
import copy
import csv
import re
import os
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from topic_analysis.common import ROOT,digest,read_json,read_jsonl,write_json,write_jsonl,write_csv

BASE=ROOT/'02_文本分析/原始抽取/交付包/data'
HOME=ROOT/'03_预测与展示/运行结果'
CORE={'CHN','USA','JPN','KOR','AUS','CAN','MEX'}
STOP=set('the a an and of in on to from for with by subject government governments company companies entities entity officials official imports exports sanctions sanctioned products product goods chinese american australian canadian japanese south korean united states against including authorities limited ltd corp corporation inc us china australia canada japan korea'.split())
STAGED_DATA=ContextVar('staged_coursework_data',default=None)


@contextmanager
def using_release(data):
    token=STAGED_DATA.set(Path(data))
    try:yield
    finally:STAGED_DATA.reset(token)


def canonical_status(status,phase):
    return 'suspended' if phase=='relief' and status in {'delayed','suspended'} else status


def day(value):
    return date.fromisoformat(value[:10]) if value else None


def apply_action_patch(action,patch):
    result=copy.deepcopy(action);detail=result['action']
    for source,target in [('set_phase','phase'),('set_target_country_code','target_country_code'),('set_target_scope','target_scope')]:
        if source in patch:result[target]=patch[source]
    if 'set_tools' in patch:detail['measure_types']=patch['set_tools']
    if 'set_action_type' in patch:detail['action_type']=patch['set_action_type']
    if 'set_status' in patch:detail['status']=patch['set_status']
    if 'set_is_new_or_upgrade' in patch:detail['is_new_or_upgrade']=patch['set_is_new_or_upgrade']
    if 'set_target_country_code' in patch and patch['set_target_country_code'] is None:
        detail['target_country_iso3']=None;detail['target_country']=None
    if patch.get('set_phase')=='relief' and detail['status'] in {'announced','implemented','expanded'}:
        detail['status']='modified'
    if patch.get('exclude_from_policy_count') or patch.get('exclude_from_strict_economic_count'):
        result['graph_eligible']=False
        result['graph_exclusion_reasons']=sorted(set(result.get('graph_exclusion_reasons',[])+['assistant_source_review_exclusion']))
        result['analysis_eligible']=False
    result['assistant_review_change']=patch['reason'];result['label_type']='assistant_reviewed_not_human_gold'
    return result


def same_event(a,b):
    fields=['source_country','target_country_code','target_scope','phase']
    if any(a[k]!=b[k] for k in fields):return False
    aa,bb=a['action'],b['action']
    if canonical_status(aa['status'],a['phase'])!=canonical_status(bb['status'],b['phase']) or aa['measure_types']!=bb['measure_types']:return False
    # A common country/commodity is not a common policy: provinces and
    # agencies can announce separate measures in the same news cycle.
    def actor(value):
        text=' '.join(re.findall('[a-z0-9]+',(value or '').casefold()))
        aliases={'us':'usa','u s':'usa','united states':'usa','united states government':'usa',
                 'china':'chn','japan':'jpn','south korea':'kor','australia':'aus',
                 'canada':'can','mexico':'mex'}
        text=re.sub(r'^the |^government of (?:the )?','',text)
        return aliases.get(text,text)
    if actor(aa.get('imposer'))!=actor(bb.get('imposer')):return False
    if a.get('government_level')!=b.get('government_level'):return False
    for field in ['announced_date','effective_date']:
        if aa.get(field) and bb.get(field) and aa[field]!=bb[field]:return False
    # Reviewed policy identities can resolve wording differences; loose product
    # similarity alone cannot prove two announcements are the same policy.
    if a.get('reviewed_policy_identity') or b.get('reviewed_policy_identity'):
        return bool(a.get('reviewed_policy_identity')) and a.get('reviewed_policy_identity')==b.get('reviewed_policy_identity')
    def products(values):
        return {' '.join(re.findall(r'[a-z0-9]+',v.casefold())) for v in values or []}
    products_a=products(aa.get('industry_or_product'))
    products_b=products(bb.get('industry_or_product'))
    if products_a and products_b and products_a!=products_b:return False
    def tokens(x):return {w for w in re.findall('[a-z0-9]+',(x or '').lower()) if w not in STOP and len(w)>1}
    x,y=tokens(aa['target_entity']),tokens(bb['target_entity'])
    return len(x&y)/len(x|y)>=.8 if x and y else (aa['target_entity'] or '').casefold()==(bb['target_entity'] or '').casefold()


def rebuild_events(actions,texts,names):
    clusters=[]
    for a in sorted((a for a in actions if a['graph_eligible']),key=lambda x:(x['available_date'] or '9999',x['action_id'])):
        found=None
        for group in reversed(clusters):
            if a['available_date'] and group[0]['available_date'] and 0<=(day(a['available_date'])-day(group[0]['available_date'])).days<=14 and all(same_event(a,member) for member in group):
                found=group;break
        if found is None:clusters.append([a])
        else:found.append(a)
    events=[]
    for group in clusters:
        first=group[0];a=first['action'];ids=sorted(x['action_id'] for x in group)
        eid='evt_'+digest([ids])[:20]  # Same identity contract as the original builder.
        dates=sorted({x['action']['announced_date'] for x in group if x['action'].get('announced_date')})
        observed=min(x['available_date'] for x in group)
        policy_date=dates[0] if len(dates)==1 else None
        temporal=all(x['temporal_eligible'] for x in group)
        strict=temporal and bool(policy_date) and not any(x.get('date_requires_review') for x in group)
        evidence=[]
        for x in group:
            quotes=[]
            for q in x['action']['evidence']:
                raw=texts[x['doc_id']]['text']
                if raw[q['start']:q['end']]!=q['quote']:raise ValueError('Revised quote mismatch')
                quotes.append({**q,'start_utf16':len(raw[:q['start']].encode('utf-16-le'))//2,
                               'end_utf16':len(raw[:q['end']].encode('utf-16-le'))//2})
            evidence.append({'action_id':x['action_id'],'doc_id':x['doc_id'],'source_url':x['source_url'],
                             'available_date':x['available_date'],'quotes':quotes})
            x['event_id']=eid
        events.append({'event_id':eid,'source':first['source_country'],'target':first['target_country_code'],
            'policy_imposers':sorted({x['action'].get('imposer') for x in group if x['action'].get('imposer')}),
            'target_scope':first['target_scope'],'target_entity':a['target_entity'],'target_entity_type':a['target_entity_type'],
            'government_levels':sorted({x['government_level'] for x in group if x.get('government_level')}),
            'phase':first['phase'],'status':canonical_status(a['status'],first['phase']),
            'reported_statuses':sorted({x['action']['status'] for x in group}),
            'reviewed_policy_identity':first.get('reviewed_policy_identity'),
            'measure_types':a['measure_types'],
            'industry_or_product':sorted({v for x in group for v in x['action']['industry_or_product']}),
            'policy_date':policy_date,'effective_dates':sorted({x['action']['effective_date'] for x in group if x['action'].get('effective_date')}),
            'first_available_date':observed,'last_available_date':max(x['available_date'] for x in group),
            'label_date':policy_date or observed,'label_date_basis':'explicit_policy_date' if policy_date else 'first_report_proxy',
            'temporal_eligible':temporal,'strict_outcome_eligible':strict,
            'label_available_date':max(policy_date or observed,min((x['available_date'] for x in group if x['action'].get('announced_date')==policy_date),default=observed)),
            'article_count':len({x['doc_id'] for x in group}),'action_count':len(group),
            'doc_ids':sorted({x['doc_id'] for x in group}),'action_ids':[x['action_id'] for x in group],'evidence':evidence,
            'display_label':names[first['source_country']]+' → '+names[first['target_country_code']]+' ｜ '+','.join(a['measure_types'])+' ｜ '+first['phase'],
            'confidence_grade':min((x['action']['confidence'] for x in group),key=lambda k:{'low':0,'medium':1,'high':2}[k]),
            'label_type':'machine_annotations_with_assistant_review_overrides_not_human_gold',
            'merge_rule':'compatible policy actors, government levels, dates, products, arguments, scope, phase, status and tools; target token Jaccard>=0.8; pairwise compatibility; fixed first-report span<=14d'})
    return events


def text_fingerprint(path):
    """Ignore platform newline differences in implementation/review identities."""
    return digest(Path(path).read_bytes().replace(b"\r\n",b"\n"))


def rebuild_features(actions,events,articles=()):
    pairs=defaultdict(list);outcomes=defaultdict(list);news=defaultdict(list)
    article_lookup={a["doc_id"]:a for a in articles}
    for article in articles:
        if not article.get('temporal_eligible') or not article.get('available_date'):continue
        for pair in set(article.get('upstream_directed_pairs',[])):
            countries=pair.split('->')
            if len(countries)==2 and countries[0] in CORE and countries[1] in CORE and countries[0]!=countries[1]:
                news[tuple(countries)].append(article)
    for a in actions:
        if (a['source_country'] in CORE and a['target_country_code'] in CORE and a['source_country']!=a['target_country_code']
                and a['temporal_eligible'] and a['available_date'] and a.get('analysis_eligible',True)):
            pairs[a['source_country'],a['target_country_code']].append(a)
    for e in events:
        if e['phase']=='new_or_upgrade' and e['strict_outcome_eligible']:
            outcomes[e['source'],e['target']].append(e)
    rows=[];end=date(2026,9,30)
    tools=['trade_restriction','tariff','financial_or_asset_freeze','export_control_or_entity_list','investment',
           'energy_or_resources','shipping_or_transport','other_economic','uncertain']
    for source in sorted(CORE):
        for target in sorted(CORE-{source}):
            series=sorted(pairs[source,target],key=lambda x:x['available_date']);days=[day(x['available_date']) for x in series]
            news_series=sorted(news[source,target],key=lambda x:x['available_date'])
            news_days=[day(x['available_date']) for x in news_series]
            t=date(2020,1,6)
            while t<=end:
                right=bisect.bisect_right(days,t);row={'imposer_country_iso3':source,'target_country_iso3':target,'as_of_date':t.isoformat()}
                for window in [7,30,90]:
                    group=series[bisect.bisect_right(days,t-timedelta(days=window)):right]
                    row[f'action_article_count_{window}d']=len({a['doc_id'] for a in group})
                    candidates=news_series[bisect.bisect_right(news_days,t-timedelta(days=window)):bisect.bisect_right(news_days,t)]
                    row[f'candidate_article_count_{window}d']=len({a['doc_id'] for a in candidates})
                    for ph in ['new_or_upgrade','preparation','relief','historical','context']:
                        row[f'{ph}_mentions_{window}d']=sum(a['phase']==ph for a in group)
                tail=series[bisect.bisect_right(days,t-timedelta(days=30)):right]
                row['reliable_action_mentions_30d']=sum(a['action']['confidence'] in {'high','medium'} and not a['action']['conditional_or_negated'] for a in tail)
                row['supplement_action_mentions_30d']=sum('annotation_origin' in article_lookup.get(a['doc_id'],{}) for a in tail)
                row['conditional_or_negated_mentions_30d']=sum(a['action']['conditional_or_negated'] for a in tail)
                row['low_confidence_mentions_30d']=sum(a['action']['confidence']=='low' for a in tail)
                for tool in tools:row[f'{tool}_mentions_30d']=sum(tool in a['action']['measure_types'] for a in tail)
                row['last_signal_date']=days[right-1].isoformat() if right else None
                row['days_since_last_signal']=(t-days[right-1]).days if right else None
                window_end=t+timedelta(days=30);complete=window_end<=end
                matches=[e for e in outcomes[source,target] if t<day(e['label_date'])<=window_end]
                row.update(outcome_window_complete=complete,label_next30d=1 if matches and complete else None,
                    label_observation='positive' if matches and complete else 'unlabeled' if complete else 'right_censored',
                    coverage='sampled_candidate_news_not_complete_event_surveillance',
                    time_split='train' if t.year<=2022 else 'validation' if t.year==2023 else 'historical_test' if t.year<=2025 else 'latest_period_diagnostic',
                    label_window_end=window_end.isoformat(),
                    label_available_date=max([window_end.isoformat()]+[e['label_available_date'] for e in matches]))
                split_end=date(2022,12,31) if t.year<=2022 else date(2023,12,31) if t.year==2023 else date(2025,12,31) if t.year<=2025 else end
                row['split_safe_for_evaluation']=complete and window_end<=split_end and day(row['label_available_date'])<=split_end
                rows.append(row);t+=timedelta(days=7)
    return rows


def active_data():
    if STAGED_DATA.get() is not None:
        folder=STAGED_DATA.get().resolve()
        if HOME.resolve() not in folder.parents:raise ValueError('Staged data leaves release root')
        manifest=read_json(folder.parent/'manifest.json')
        for name,sha in manifest['data_sha256'].items():
            if digest((folder/name).read_bytes())!=sha:raise ValueError('Staged file hash mismatch: '+name)
        return folder
    pointer=HOME/'active.json'
    if not pointer.exists():raise FileNotFoundError('Current release is missing; run: python run.py rebuild')
    info=read_json(pointer);folder=(ROOT/info['data_directory'].replace('\\','/')).resolve()
    if HOME.resolve() not in folder.parents:raise ValueError('Active data path leaves revised release root')
    manifest=read_json(folder.parent/'manifest.json')
    if manifest['version']!=info['version']:raise ValueError('Active release version mismatch')
    for name,sha in manifest['data_sha256'].items():
        if digest((folder/name).read_bytes())!=sha:raise ValueError('Active revised file hash mismatch: '+name)
    return folder


def active_predictions():
    if STAGED_DATA.get() is not None:return active_data().parent/'ranking'
    pointer=HOME/'active.json'
    data=active_data()
    folder=(ROOT/read_json(pointer)['ranking_directory'].replace('\\','/')).resolve()
    if folder!=data.parent/'ranking':raise ValueError('Predictions must belong to the current release')
    return folder


def publish_release(data):
    """Publish only a fully validated release, replacing the pointer atomically."""
    data=Path(data).resolve();directory=data.parent
    with using_release(data):
        active_data()
        receipt=read_json(directory/'coursework/program_acceptance.json')
        if not receipt.get('passed') or receipt['data_version']!=directory.name:
            raise ValueError('Cannot publish an unverified release')
        # Reverify outputs now, rather than trusting an older acceptance receipt.
        from .coursework import verify
        verify()
    pointer={'version':directory.name,'data_directory':data.relative_to(ROOT).as_posix(),
             'ranking_directory':(directory/'ranking').relative_to(ROOT).as_posix(),
             'count_forecast_directory':(directory/'count_forecast').relative_to(ROOT).as_posix()}
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=HOME,suffix='.json',delete=False) as stream:
        import json
        json.dump(pointer,stream,ensure_ascii=False,indent=2);temporary=Path(stream.name)
    try:os.replace(temporary,HOME/'active.json')
    finally:temporary.unlink(missing_ok=True)
    write_json(HOME/'最终检查.json',read_json(directory/'final_checks.json'))


def build():
    articles=read_jsonl(BASE/'articles.jsonl');texts={r['doc_id']:r for r in read_jsonl(BASE/'article_texts.jsonl')}
    actions=read_jsonl(BASE/'policy_actions.jsonl');original=copy.deepcopy(actions)
    source_events={e['event_id']:e for e in read_jsonl(BASE/'policy_events.jsonl')}
    patches=read_json(Path(__file__).with_name('direct_corrections.json'))
    windows=read_json(ROOT/'02_文本分析/分析结果/研究框架补全/assistant_audit/window_packets.json')
    extra={57:('context',None,True,'1260H listing is not an immediate 2025 export restriction'),
           60:('context',None,True,'Potash adjustment does not establish new or upgraded restriction'),
           27:(None,['trade_restriction'],False,'UFLPA import restriction, not export control'),
           74:(None,['trade_restriction'],False,'Defense procurement access restriction, not export control'),
           76:('context',None,True,'All foreign-made routers; strict bilateral China target not established')}
    for n,(phase,tools,exclude,reason) in extra.items():
        for event in windows[n-1]['candidates']:
            for aid in source_events[event['event_id']]['action_ids']:
                p={'action_id':aid,'reason':reason}
                if phase:p['set_phase']=phase
                if tools:p['set_tools']=tools
                if exclude:p['exclude_from_policy_count']=True
                patches.append(p)
    lookup=defaultdict(list)
    for p in patches:lookup[p['action_id']].append(p)
    unknown=set(lookup)-{a['action_id'] for a in actions}
    if unknown:raise ValueError('Unknown corrected action IDs')
    doc39=next(r['doc_id'] for r in read_json(ROOT/'02_文本分析/分析结果/研究框架补全/assistant_audit/document_index.json') if r['audit_doc_id']=='D039')
    by_doc={a['doc_id']:a for a in articles}
    by_doc[doc39]['temporal_eligible']=False
    by_doc[doc39]['temporal_quality_flags'].append('assistant_verified_2021_body_with_2025_metadata')
    relative_ids=set(source_events[windows[82]['candidates'][0]['event_id']]['action_ids'])
    changes=[]
    for i,a in enumerate(actions):
        for p in lookup[a['action_id']]:a=apply_action_patch(a,p)
        if a['doc_id']==doc39:
            a['temporal_eligible']=False;a['temporal_quality_flags']=by_doc[doc39]['temporal_quality_flags']
        if a['action_id'] in relative_ids:
            a['date_requires_review']=True
            a['action']['announced_date']=None
            a['temporal_quality_flags']=sorted(set(a['temporal_quality_flags']+['relative_weekday_policy_date_uncertain']))
        if a!=original[i]:changes.append({'action_id':a['action_id'],'doc_id':a['doc_id'],'before':original[i],'after':copy.deepcopy(a)})
        a['original_event_id']=a.pop('event_id',None);a['event_id']=None;actions[i]=a
    from .coursework_data import resolve
    coursework=resolve(actions,articles,texts)
    from .full_corpus import append_supplement,SUPPLEMENT
    supplement_annotations=append_supplement(articles,texts,actions)
    identities=read_json(Path(__file__).with_name('policy_identity_overrides.json'))
    by_id={a['action_id']:a for a in actions}
    for identity in identities:
        for item in identity['members']:
            a=by_id[item['action_id']]
            if not any(item['quote'] in q['quote'] for q in a['action']['evidence']):
                raise ValueError('Reviewed policy identity evidence changed')
            a['reviewed_policy_identity']=identity['policy_id']
    changes=[]
    original_by_id={a['action_id']:a for a in original}
    for a in actions:
        before=original_by_id.get(a['action_id'])
        comparable={k:v for k,v in a.items() if k not in {'original_event_id','event_id'}}
        if before is None or comparable!={k:v for k,v in before.items() if k!='event_id'}:
            changes.append({'action_id':a['action_id'],'doc_id':a['doc_id'],'before':before,'after':copy.deepcopy(a)})
    fingerprints={name:digest((BASE/name).read_bytes()) for name in ['articles.jsonl','policy_actions.jsonl','policy_events.jsonl','article_texts.jsonl','annotations_1800.jsonl','graph_nodes.csv']}
    pipeline_files=[Path(__file__),Path(__file__).with_name('coursework_data.py'),
                    Path(__file__).with_name('final_checks.py'),Path(__file__).with_name('coursework_analysis.py'),
                    Path(__file__).with_name('coursework.py'),
                    Path(__file__).with_name('full_corpus.py'),ROOT/'03_预测与展示/topic_analysis/experiments.py',
                    ROOT/'03_预测与展示/topic_analysis/models.py',ROOT/'03_预测与展示/topic_analysis/corpus.py',ROOT/'run.py',
                    ROOT/'03_预测与展示/topic_analysis/analysis.py',ROOT/'03_预测与展示/downstream/count_forecast.py',
                    ROOT/'03_预测与展示/downstream/forecast.py',ROOT/'03_预测与展示/downstream/integration.py',
                    ROOT/'03_预测与展示/downstream/contracts.py',Path(__file__).with_name('restoration.py'),
                    Path(__file__).with_name('git_largefiles.py'),ROOT/'.gitattributes',ROOT/'03_预测与展示/downstream/server.py',ROOT/'03_预测与展示/downstream/index.html',ROOT/'03_预测与展示/downstream/coursework.js']
    pipeline_sha256={str(p.relative_to(ROOT)).replace('\\','/'):text_fingerprint(p) for p in pipeline_files}
    review_files=[Path(__file__).with_name('policy_identity_overrides.json')]
    review_files+=list((ROOT/'02_文本分析/分析结果/研究框架补全/assistant_audit').glob('*.json'))
    review_files+=list((ROOT/'02_文本分析/分析结果/研究框架补全/assistant_audit').glob('*.jsonl'))
    review_files+=list((ROOT/'02_文本分析/分析结果/研究框架补全/attitudes').glob('*.jsonl'))
    review_sha256={str(p.relative_to(ROOT)).replace('\\','/'):text_fingerprint(p) for p in sorted(review_files)}
    supplement_sha256={str(p.relative_to(SUPPLEMENT)).replace('\\','/'):text_fingerprint(p) for p in [SUPPLEMENT/'summary.json',SUPPLEMENT/'数据包/manifest.json',SUPPLEMENT/'candidates_remaining.jsonl',*sorted((SUPPLEMENT/'程序判别').glob('*.jsonl'))]}
    version=digest([fingerprints,patches,doc39,sorted(relative_ids),pipeline_sha256,review_sha256,supplement_sha256,'integrated-full-corpus-v2'])[:16]
    directory=HOME/version;data=directory/'data';data.mkdir(parents=True,exist_ok=True)
    if (directory/'coursework/program_acceptance.json').exists():
        # Re-running identical code/inputs must not truncate a published dataset.
        from .coursework import verify
        with using_release(data):verify()
        return data
    with (BASE/'graph_nodes.csv').open(encoding='utf-8-sig') as f:nodes=list(csv.DictReader(f))
    names={n['id']:n['name_zh'] for n in nodes}
    events=rebuild_events(actions,texts,names);features=rebuild_features(actions,events,articles)
    for name,rows in [('articles.jsonl',articles),('article_texts.jsonl',texts.values()),('policy_actions.jsonl',actions),('policy_events.jsonl',events)]:
        write_jsonl(data/name,rows)
    by_doc=defaultdict(list)
    for a in actions:by_doc[a['doc_id']].append(a)
    annotations=read_jsonl(BASE/'annotations_1800.jsonl')
    annotations.extend(supplement_annotations)
    for record in annotations:
        record['annotation']['actions']=[a['action'] for a in by_doc[record['doc_id']]]
        record['coursework_data_version']=version
        record['coursework_review_source']='AI辅助审核与原始模型标注，未冒称真人逐条标注'
    write_jsonl(data/'annotations.jsonl',annotations)
    supplement_doc_ids={r['doc_id'] for r in supplement_annotations}
    write_jsonl(data/'lineage.jsonl',({'doc_id':a['doc_id'],
        'upstream_event_ids':a.get('upstream_event_ids',[]),
        'upstream_directed_pairs':a.get('upstream_directed_pairs',[]),
        'source_delivery':'02_文本分析/全量补标' if a['doc_id'] in supplement_doc_ids else '02_文本分析/原始抽取/交付包',
        'annotation_origin':a.get('annotation_origin',{'kind':'original_model_annotations_with_review_overrides'}),
        'available_date':a['available_date'],'temporal_eligible':a['temporal_eligible'],
        'actions':[{'action_id':x['action_id'],'event_id':x['event_id'],
                    'graph_eligible':x['graph_eligible'],'exclusion_reasons':x.get('graph_exclusion_reasons',[])} for x in by_doc[a['doc_id']]]}
        for a in articles))
    import shutil
    for name in ['source_article_coverage.jsonl','source_event_coverage.jsonl']:
        shutil.copyfile(SUPPLEMENT/'程序判别'/name,data/name)
    write_jsonl(directory/'quality/analysis_texts.jsonl',coursework.pop('derived_texts'))
    write_json(directory/'coursework_dispositions.json',coursework)
    used={e[k] for e in events for k in ['source','target']}
    for n in nodes:n['has_extracted_event']=n['id'] in used;n['upstream_covered']=n['id'] in CORE
    write_csv(data/'graph_nodes.csv',nodes);write_csv(data/'graph_edges.csv',[{k:v for k,v in e.items() if k!='evidence'} for e in events])
    write_csv(data/'dyad_week_features.csv',features)
    write_json(data/'feature_definitions.json',{
        'candidate_article_count':'Distinct fixed-pool candidate articles by upstream_directed_pairs and available_date, independent of extracted action presence. Upstream directions are retrieval metadata, not verified policy labels.',
        'action_article_count':'Distinct articles with analysis-eligible extracted actions for the directed country pair.',
        'windows':'(as_of_date - window_days, as_of_date]; temporally eligible articles/actions only.',
        'reliable_action_mentions_30d':'High/medium confidence non-conditional analysis-eligible actions; not independent verified truth.',
        'supplement_action_mentions_30d':'Actions from teammate supplement; source is not a confidence grade.'})
    positives=[{'event_id':e['event_id'],'imposer_country_iso3':e['source'],'target_country_iso3':e['target'],
        'target_scope':e['target_scope'],'event_date':e['label_date'],'date_basis':e['label_date_basis'],
        'first_available_date':e['first_available_date'],'strict_outcome_eligible':e['strict_outcome_eligible'],
        'measure_types':e['measure_types'],'doc_ids':e['doc_ids']} for e in events if e['phase']=='new_or_upgrade']
    write_csv(data/'positive_outcomes.csv',positives)
    write_jsonl(directory/'applied_changes.jsonl',changes)
    from .full_corpus import reusable_topics
    topic_out=reusable_topics(data) or ROOT/'02_文本分析/分析结果/主题分析_全语料'/version
    supplement_doc_ids={r['doc_id'] for r in supplement_annotations}
    manifest={'version':version,'fingerprint_schema':'normalized-text-v2','source_sha256':fingerprints,'pipeline_sha256':pipeline_sha256,'review_sha256':review_sha256,
        'supplement_sha256':supplement_sha256,'scope':'full_available_evidence',
        'topic_directory':topic_out.relative_to(ROOT).as_posix(),
        'source_coverage':read_json(SUPPLEMENT/'summary.json'),
        'data_sha256':{p.name:digest(p.read_bytes()) for p in data.iterdir()},
        'counts':{'articles':len(articles),'actions':len(actions),'events':len(events),'features':len(features),
                  'changed_actions':len(changes),
                  'modified_existing_actions':sum(c['before'] is not None for c in changes),
                  'added_actions':sum(c['before'] is None for c in changes),
                  'supplement_actions':sum(a['doc_id'] in supplement_doc_ids for a in actions),
                  'strict_positive_events':sum(e['strict_outcome_eligible'] for e in positives)},
        'event_phases':dict(Counter(e['phase'] for e in events)),
        'boundary':'Versioned assistant-reviewed subset corrections, not exhaustive truth verification; unknown outcomes remain unlabeled.'}
    write_json(directory/'manifest.json',manifest)
    print(manifest['counts']);return data


if __name__=='__main__':build()
