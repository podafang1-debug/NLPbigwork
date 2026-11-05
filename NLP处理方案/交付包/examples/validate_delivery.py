"""Offline integration checks for the frozen NLP release. Standard library only."""
from pathlib import Path
from datetime import date,timedelta
import csv
import hashlib
import json
import re

ROOT=Path(__file__).resolve().parents[1]
if not (ROOT/'release_summary.json').exists(): ROOT=ROOT/'交付包'
def rows(name):return [json.loads(s) for s in (ROOT/'data'/name).read_text(encoding='utf-8').splitlines() if s.strip()]
def csvrows(name):
    with (ROOT/'data'/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def schema_check(value,schema,path='annotation'):
    expected=schema.get('type');types=expected if isinstance(expected,list) else [expected] if expected else []
    kinds={'object':lambda x:isinstance(x,dict),'array':lambda x:isinstance(x,list),'string':lambda x:isinstance(x,str),
           'null':lambda x:x is None,'integer':lambda x:isinstance(x,int) and not isinstance(x,bool),'boolean':lambda x:isinstance(x,bool),'number':lambda x:isinstance(x,(int,float)) and not isinstance(x,bool)}
    if types:assert any(kinds[t](value) for t in types),f'{path}: type {expected}'
    if 'enum' in schema:assert value in schema['enum'],f'{path}: enum'
    if isinstance(value,dict):
        assert set(schema.get('required',[]))<=set(value),f'{path}: required fields'
        props=schema.get('properties',{})
        if schema.get('additionalProperties') is False:assert set(value)<=set(props),f'{path}: unknown fields'
        for k,v in value.items():
            if k in props:schema_check(v,props[k],path+'.'+k)
    if isinstance(value,list):
        if schema.get('uniqueItems'):assert len({json.dumps(x,sort_keys=True) for x in value})==len(value),f'{path}: duplicates'
        for i,v in enumerate(value):schema_check(v,schema.get('items',{}),f'{path}[{i}]')
    if isinstance(value,str):
        if 'pattern' in schema:assert re.search(schema['pattern'],value),f'{path}: pattern'
        if 'minLength' in schema:assert len(value)>=schema['minLength'],f'{path}: minLength'
    if isinstance(value,(int,float)) and 'minimum' in schema:assert value>=schema['minimum'],f'{path}: minimum'

def main():
    summary=json.loads((ROOT/'release_summary.json').read_text(encoding='utf-8'))
    manifest=json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))
    for entry in manifest['files']:
        p=ROOT/entry['path'];assert p.is_file(),str(p)
        assert p.stat().st_size==entry['bytes'] and hashlib.sha256(p.read_bytes()).hexdigest()==entry['sha256'],f'changed file: {entry["path"]}'
    ann=rows('annotations_1800.jsonl');articles={r['doc_id']:r for r in rows('articles.jsonl')};texts={r['doc_id']:r for r in rows('article_texts.jsonl')}
    assert len(ann)==len({r['doc_id'] for r in ann})==1800
    assert {r['doc_id'] for r in ann}==set(articles)==set(texts)
    schema=json.loads((ROOT/'schemas/article_annotation.schema.json').read_text(encoding='utf-8'))
    quote_count=0
    for r in ann:
        a=r['annotation'];schema_check(a,schema);assert a['annotation_status']=='complete'
        text=texts[r['doc_id']]['text']
        for action in a['actions']:
            assert action['evidence']
            for ev in action['evidence']:
                assert text[ev['start']:ev['end']]==ev['quote'];quote_count+=1
        meta=articles[r['doc_id']]
        if meta['publication_date']:assert meta['available_date']>=meta['publication_date']
        if meta['first_seen_at']:assert meta['available_date']>=meta['first_seen_at'][:10]
    assert quote_count==summary['verbatim_evidence_quotes']
    actions=rows('policy_actions.jsonl');amap={a['action_id']:a for a in actions};assert len(amap)==len(actions)==summary['action_records']
    events=rows('policy_events.jsonl');emap={e['event_id']:e for e in events};nodes={n['id'] for n in csvrows('graph_nodes.csv')}
    assert len(events)==len(emap)==summary['policy_events']
    for e in events:
        assert e['source'] in nodes and e['target'] in nodes and e['source']!=e['target']
        assert e['phase'] in {'new_or_upgrade','preparation','relief'}
        linked=[amap[x] for x in e['action_ids']]
        assert all(a['event_id']==e['event_id'] and a['graph_eligible'] for a in linked)
        assert all((a['source_country'],a['target_country_code'],a['target_scope'],a['phase'])==(e['source'],e['target'],e['target_scope'],e['phase']) for a in linked)
        dates=[date.fromisoformat(a['available_date']) for a in linked];assert (max(dates)-min(dates)).days<=14
        for evidence in e['evidence']:
            text=texts[evidence['doc_id']]['text']
            for q in evidence['quotes']:
                assert text[q['start']:q['end']]==q['quote']
                assert len(text[:q['start']].encode('utf-16-le'))//2==q['start_utf16']
                assert len(text[:q['end']].encode('utf-16-le'))//2==q['end_utf16']
    ui=json.loads((ROOT/'data/ui_bundle.json').read_text(encoding='utf-8'))
    assert {e['event_id'] for e in ui['edges']}==set(emap)==set(ui['event_details'])
    assert ui['risk_predictions']==[]
    features=csvrows('dyad_week_features.csv');seen=set();cutoff=date.fromisoformat(summary['feature_observation_cutoff'])
    for f in features:
        key=(f['imposer_country_iso3'],f['target_country_iso3'],f['as_of_date']);assert key not in seen;seen.add(key)
        assert key[0]!=key[1]
        asof=date.fromisoformat(f['as_of_date']);assert not f['last_signal_date'] or f['last_signal_date']<=f['as_of_date']
        assert f['label_next30d'] in {'','1'}
        if asof+timedelta(days=30)>cutoff:assert f['label_observation']=='right_censored' and not f['label_next30d']
        assert f['label_window_end']==(asof+timedelta(days=30)).isoformat()
        if f['split_safe_for_evaluation']=='True':
            assert f['outcome_window_complete']=='True'
            end='2022-12-31' if f['time_split']=='train' else '2023-12-31' if f['time_split']=='validation' else '2025-12-31' if f['time_split']=='historical_test' else cutoff.isoformat()
            assert f['label_window_end']<=end
    assert len(features)==summary['dyad_week_feature_rows']
    outcomes=csvrows('positive_outcomes.csv')
    assert {r['event_id'] for r in outcomes}=={e['event_id'] for e in events if e['phase']=='new_or_upgrade'}
    result={'passed':True,'documents':len(ann),'action_records':len(actions),'policy_events':len(events),'exact_quotes_checked':quote_count,
            'weekly_rows_checked':len(features),'manifest_files_checked':len(manifest['files']),
            'checks':['schema','complete-document-coverage','source-span-equality','foreign-keys','graph-scope-and-direction','14-day-window','UTF16-offsets','as-of-time-order','no-fabricated-zero-labels','right-censoring','UI-links','file-hashes'],
            'boundary':'These are structural/data-integrity checks, not independent factual accuracy against human gold.'}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return result
if __name__=='__main__':main()
