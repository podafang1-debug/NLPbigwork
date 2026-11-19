"""Actual HTTP route checks against the local read-only service."""
import json
from urllib.request import urlopen
from urllib.error import HTTPError
from topic_analysis.common import ROOT,write_json


def run(base='http://127.0.0.1:8765'):
    def get(path):
        with urlopen(base+path,timeout=10) as response:
            return json.load(response)
    from research_completion.revised_release import active_data
    data=active_data()
    from topic_analysis.common import read_jsonl
    health=get('/v1/health');assert health['events']==len(read_jsonl(data/'policy_events.jsonl')) and health['articles']==len(read_jsonl(data/'articles.jsonl'))
    assert health.get('data_version')==data.parent.name,'Restart service: HTTP process is using an older data snapshot'
    listing=get('/v1/events?limit=2');assert len(listing['items'])==2 and listing['next_cursor']
    event=get('/v1/events/'+listing['items'][0]['event_id'])
    evidence=event['evidence'][0]
    article=get('/v1/articles/'+evidence['doc_id']);assert article['article']['doc_id']==evidence['doc_id']
    for q in evidence['quotes']:
        text=article['text'].encode('utf-16-le')
        assert text[q['start_utf16']*2:q['end_utf16']*2].decode('utf-16-le')==q['quote']
    graph=get('/v1/graph?source=USA&from=2024-01-01');assert 'coverage' in graph
    assert all(e['source']=='USA' and e['first_available_date']>='2024-01-01' for e in graph['edges'])
    pred=get('/v1/predictions');assert pred['items'] and all(r['risk_next30d'] is None for r in pred['items'])
    counts=get('/v1/count-predictions?source=USA&target=CHN&phase=relief')
    assert counts['items'] and all((r['source'],r['target'],r['phase'])==('USA','CHN','relief') for r in counts['items'])
    selected=get('/v1/predictions?source=USA&target=CHN&as_of_date='+counts['as_of_date'])
    assert len(selected['items'])==1
    assert get('/v1/processing')['counts']['articles']==health['articles']
    assert article['lineage']['doc_id']==evidence['doc_id']
    analysis=get('/v1/analysis');assert analysis['version']==health['data_version']
    assert get('/v1/topics')['items']
    assert len(get('/v1/graph?core7=true')['nodes'])==7
    try:get('/v1/events?limit=-1');raise AssertionError('Bad pagination should fail')
    except HTTPError as error:assert error.code==400
    with urlopen(base+'/',timeout=10) as response:assert '证据查询' in response.read().decode('utf-8')
    result={'passed':True,'actual_http':True,'events':health['events'],'articles':health['articles'],
            'data_version':health['data_version'],
            'checked':['health','pagination','contract aliases','graph','event','article','UTF16 evidence','ranking','count forecast filters','lineage','processing','analysis','topics','core7 filter','400 validation','HTML'],
            'browser_interaction_tested':False,'note':'This command checks HTTP; real browser checks are recorded separately in coursework/browser_acceptance.json.'}
    from research_completion.revised_release import active_predictions
    write_json(active_predictions()/'http_acceptance.json',result)
    print(result)


if __name__=='__main__':run()
