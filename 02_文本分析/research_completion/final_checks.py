"""Cross-check active review fixes, statistics, model outputs and API input versions."""
import copy
import csv
from collections import Counter,defaultdict
from pathlib import Path

import numpy as np

from topic_analysis.common import ROOT,digest,read_json,read_jsonl,write_json,write_jsonl,write_csv
from .revised_release import active_data,active_predictions,HOME
from .attitudes import OUT,strength


def revised_views(data):
    directory=data.parent
    actions=read_jsonl(data/'policy_actions.jsonl');by_action={a['action_id']:a for a in actions}
    articles={a['doc_id']:a for a in read_jsonl(data/'articles.jsonl')}
    authored=read_json(OUT/'assistant_audit/已阅读原文判断.json')
    index={x['audit_doc_id']:x['doc_id'] for x in read_json(OUT/'assistant_audit/document_index.json')}
    text_reviews={r['action_id']:r['judgment'] for r in read_jsonl(OUT/'assistant_audit/text_review.jsonl')}
    sentiment_reviews={index[r['doc']]:r for r in authored if 'sentiment' in r}
    sentiment=read_jsonl(OUT/'attitudes/article_sentiment.jsonl')
    from .full_corpus import topic_root,attitude_proposals
    if read_json(directory/'manifest.json').get('scope')=='full_available_evidence':
        proposal_dir=attitude_proposals(data,topic_root(data))
        # The full-corpus prototypes replace legacy automatic proposals; direct
        # reading judgments are applied below and remain explicitly separate.
        sentiment=read_jsonl(proposal_dir/'article_sentiment.jsonl')
    sentiment_ids={r['doc_id'] for r in sentiment}
    sentiment.extend({'doc_id':doc,'annotation_origin':'not_reviewed','human_verified':False,
                     'sentiment':{'label':'uncertain','source':'not_reviewed','is_probability':False}}
                    for doc in articles if doc not in sentiment_ids)
    attitudes=read_jsonl(OUT/'attitudes/action_attitudes.jsonl')
    if read_json(directory/'manifest.json').get('scope')=='full_available_evidence':
        attitudes=read_jsonl(proposal_dir/'action_attitudes.jsonl')
    known={r['action_id'] for r in attitudes}
    for a in actions:
        if a['action_id'] not in known:
            attitudes.append({'action_id':a['action_id'],'doc_id':a['doc_id'],
                'stance_toward_this_action':{'label':'uncertain','source':'not_reviewed','is_probability':False},
                'annotation_origin':'not_reviewed','human_verified':False,
                'review_evidence':a['action']['evidence'][0]['quote']})
    for r in sentiment:
        r['data_version']=directory.name
        if r['doc_id'] in sentiment_reviews:
            j=sentiment_reviews[r['doc_id']]
            r['baseline_sentiment']=r['sentiment']
            r['sentiment']={'label':j['sentiment'],'source':'current_assistant_direct_reading','is_probability':False}
            r['annotation_origin']='current_assistant_direct_reading';r['review_evidence']=j['quote']
    for r in attitudes:
        a=by_action[r['action_id']]
        r['stance_reviewed']=r['action_id'] in text_reviews
        r.update({k:a[k] for k in ['source_country','target_country_code','target_scope','phase']})
        r['data_version']=directory.name;r['analysis_eligible']=a.get('analysis_eligible',True)
        quote='\n'.join(q['quote'] for q in a['action']['evidence'])
        r['strength']=strength(a['action'],quote)
        if r['action_id'] in text_reviews:
            j=text_reviews[r['action_id']]
            r['baseline_stance']=r['stance_toward_this_action']
            r['stance_toward_this_action']={'label':j['stance'],'source':'current_assistant_direct_reading','is_probability':False}
            r['strength']={'level_proposal':int(j['strength']) if j['strength'].isdigit() else None,'rubric':'form_v1',
                           'source':'current_assistant_direct_reading'}
            r['annotation_origin']='current_assistant_direct_reading';r['review_evidence']=j['quote']
    write_jsonl(directory/'attitudes/article_sentiment.jsonl',sentiment)
    write_jsonl(directory/'attitudes/action_attitudes.jsonl',attitudes)
    write_json(directory/'attitudes/manifest.json',{'data_version':directory.name,'article_records':len(sentiment),
        'action_records':len(attitudes),'directly_reviewed_articles':len(sentiment_reviews),
        'directly_reviewed_actions':sum(r['stance_reviewed'] for r in attitudes),
        'unreviewed_actions':sum(not r['stance_reviewed'] for r in attitudes),
        'others':'Uncertain baseline outputs retained for reference; coursework stance conclusions use reviewed cases.',
        'human_gold':False})
    topic_reviews=read_jsonl(OUT/'assistant_audit/topic_review.jsonl')
    write_csv(directory/'topics/审核后主题归属.csv',[{'doc_id':r['doc_id'],'method':r['method'],
        'assessment':r['conclusion'],'include_in_reviewed_display':r['conclusion'] in {'supported','partial'},
        'warning':r['note'],'original_model_unchanged':True} for r in topic_reviews])
    # Topic coordinates and vectors depend on unchanged text. Only action/evidence attribution is refreshed.
    from .full_corpus import topic_root
    topic_out=topic_root(data)
    selected=read_jsonl(topic_out/'prepared/articles.jsonl')
    by_doc=defaultdict(list)
    for a in actions:
        if a.get('analysis_eligible',True):by_doc[a['doc_id']].append(a)
    updated=[]
    for r in selected:
        r={**r,**articles[r['doc_id']]}
        aa=by_doc[r['doc_id']]
        r['dyads']=sorted({a['source_country']+'->'+a['target_country_code'] for a in aa if a['source_country'] and a['target_country_code']})
        r['phases']=sorted({a['phase'] for a in aa});r['measure_types']=sorted({v for a in aa for v in a['action']['measure_types']})
        r['event_ids']=sorted({a['event_id'] for a in aa if a['event_id']})
        updated.append(r)
    from topic_analysis.interpretation import localized_dyads
    from topic_analysis.analysis import membership_tables,event_topic_rows,refresh_action_links
    cfg=read_json(topic_out/'effective_config.json')
    for method in cfg['experiments']:
        original=topic_out/'experiments'/method
        assignments=read_jsonl(original/'article_topics.jsonl')
        tables=membership_tables(updated,assignments,read_jsonl(data/'policy_events.jsonl'),cfg)
        for name,rows in tables.items():write_csv(directory/'topics'/method/(name+'.csv'),rows)
        units=refresh_action_links(read_jsonl(original/'units.jsonl'),actions);labels=np.load(original/'labels.npy',allow_pickle=False)
        if len(units)!=len(labels):raise ValueError('Topic span/label mismatch')
        write_csv(directory/'topics'/method/'event_topics.csv',
                  event_topic_rows(updated,units,labels,read_jsonl(data/'policy_events.jsonl')))
        if method in {'semantic_segments','semantic_evidence'}:
            joined=[{**u,'topic':int(label)} for u,label in zip(units,labels)]
            for scope in ['all','country','entity_country']:
                aa=actions if scope=='all' else [a for a in actions if a['target_scope']==scope]
                write_csv(directory/'topics'/method/('evidence_core7_'+scope+'.csv'),
                          localized_dyads(joined,aa,{r['doc_id']:r for r in updated}))
    write_json(directory/'topics/manifest.json',{'data_version':directory.name,'content_articles':len(updated),
        'topic_coordinates_reused':True,'action_links_refreshed_from_current_evidence':True,
        'reason':'Source text and model parameters unchanged; source-span action links, action-attribution and time tables recomputed.',
        'source_assignments_sha256':{m:digest((topic_out/'experiments'/m/'article_topics.jsonl').read_bytes()) for m in cfg['experiments']},
        'reviewed_display_assessments':dict(Counter(r['conclusion'] for r in topic_reviews)),
        'unreviewed_documents_not_assumed_correct':True})


def run(write_global=True):
    data=active_data();directory=data.parent
    actions=read_jsonl(data/'policy_actions.jsonl');events=read_jsonl(data/'policy_events.jsonl')
    texts={r['doc_id']:r['text'] for r in read_jsonl(data/'article_texts.jsonl')}
    revisions=read_jsonl(directory/'applied_changes.jsonl')
    ranking=read_json(active_predictions()/'evaluation.json')
    counts=read_json(directory/'count_forecast/evaluation.json')
    feature_hash=digest((data/'dyad_week_features.csv').read_bytes())
    if ranking['input_sha256']!=feature_hash or counts['feature_input_sha256']!=feature_hash:
        raise ValueError('Forecast feature versions differ from active data')
    if counts['input_sha256']!=digest((data/'policy_events.jsonl').read_bytes()):raise ValueError('Count target event version differs')
    linked={a['action_id']:a for a in actions}
    for e in events:
        for aid in e['action_ids']:
            a=linked[aid]
            if not a['graph_eligible'] or a['event_id']!=e['event_id'] or a['phase']!=e['phase'] or a['action']['measure_types']!=e['measure_types']:
                raise ValueError('Action-event inconsistency after review')
        for ev in e['evidence']:
            for q in ev['quotes']:
                raw=texts[ev['doc_id']]
                if raw[q['start']:q['end']]!=q['quote'] or raw.encode('utf-16-le')[q['start_utf16']*2:q['end_utf16']*2].decode('utf-16-le')!=q['quote']:
                    raise ValueError('Quote or UI highlight mismatch')
    revised_views(data)
    from .coursework_analysis import run as analyze_coursework
    analyze_coursework()
    from downstream.server import Store
    store=Store();health=store.query('/v1/health',{});predictions=store.query('/v1/predictions',{})
    if health['data_version']!=directory.name or len(store.events)!=len(events):raise ValueError('API store on wrong release')
    http_path=active_predictions()/'http_acceptance.json'
    http=read_json(http_path) if http_path.exists() else {}
    http_passed=bool(http.get('passed') and http.get('actual_http') and
                     http.get('data_version')==directory.name and http.get('events')==len(events))
    browser_file=directory/'coursework/browser_acceptance.json'
    browser=read_json(browser_file) if browser_file.exists() else {}
    browser_passed=bool(browser.get('passed') and browser.get('data_version')==directory.name)
    result={'active_version':directory.name,'changed_actions':len(revisions),'events':len(events),
            'features':read_json(directory/'manifest.json')['counts']['features'],
            'ranking_folds':len(ranking['folds']),'count_forecast_comparisons':len(counts['metrics']),
            'source_quotes_and_utf16_verified':True,'api_store_matches_active_version':True,
            'forecast_versions_match':True,'latest_ranking_rows':len(predictions['items']),
            'actual_http_verified_for_active_version':http_passed,
            'browser_interaction_verified':browser_passed,
            'assistant_review_coverage':456,'calibrated_true_event_risk_available':False,
            'remaining':['Independent event coverage and confirmed negatives are unavailable.',
                         'Full-corpus stance prototypes remain exploratory; coursework conclusions are restricted to reviewed cases.',
                         'All available-evidence documents are included; missing source text stays unknown. Supplement rule labels are low-confidence, not equivalent to model-audited labels.',
                         '456 frozen review tasks do not cover every action; coursework review scope is explicitly documented.',
                         'AI-assisted review and corpus sampling limits are documented; independent gold is not a coursework requirement.']}
    write_json(directory/'final_checks.json',result)
    if write_global:write_json(HOME/'最终检查.json',result)
    print(result);return result


if __name__=='__main__':run()
