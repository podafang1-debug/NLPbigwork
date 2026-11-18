"""Loopback-only read-only service implementing the frozen release's query routes."""
import csv
import json
from collections import Counter
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse,parse_qs

from topic_analysis.common import ROOT,read_jsonl,read_json


class Store:
    def __init__(self):
        from research_completion.revised_release import active_data
        data=active_data()
        self.data_directory=data
        self.version=data.parent.name
        self.events={r['event_id']:r for r in read_jsonl(data/'policy_events.jsonl')}
        self.articles={r['doc_id']:r for r in read_jsonl(data/'articles.jsonl')}
        self.texts={r['doc_id']:r for r in read_jsonl(data/'article_texts.jsonl')}
        with (data/'graph_nodes.csv').open(encoding='utf-8-sig') as stream:
            self.nodes=list(csv.DictReader(stream))
        for node in self.nodes:
            for field in ['upstream_covered','has_extracted_event']:
                node[field]=node[field]=='True'

    def query(self,path,q):
        q=dict(q)
        for original,alias in [('from','start'),('to','end'),('measure','measure_type')]:
            if original in q:q[alias]=q[original]
        if path=='/v1/health':return {'ok':True,'events':len(self.events),'articles':len(self.articles),'mode':'loopback_read_only','data_version':self.version}
        if path=='/v1/analysis':return read_json(self.data_directory.parent/'coursework/summary.json')
        if path=='/v1/topics':return {'data_version':self.version,'items':read_json(self.data_directory.parent/'coursework/主题摘要与证据.json')}
        if path=='/v1/review-cases':return {'data_version':self.version,'items':read_jsonl(self.data_directory.parent/'coursework/立场案例.jsonl')}
        if path=='/v1/predictions':
            folder=self.data_directory.parent/'ranking';p=folder/'predictions.json'
            if p.exists():
                evaluation=read_json(folder/'evaluation.json')
                from topic_analysis.common import digest
                if evaluation.get('input_sha256')!=digest((self.data_directory/'dyad_week_features.csv').read_bytes()):
                    raise ValueError('Prediction and loaded data versions differ; rebuild predictions or restart service')
            rows=read_json(p) if p.exists() else []
            if q.get('as_of_date'):rows=[r for r in rows if r['as_of_date']==q['as_of_date']]
            else:
                latest=max((r['as_of_date'] for r in rows),default='')
                rows=[r for r in rows if r['as_of_date']==latest]
            return {'items':rows,'risk_prediction_status':'not_calibrated','note':'Only experimental observation-ranking scores; risk_next30d is null.'}
        if path.startswith('/v1/articles/'):
            key=path.rsplit('/',1)[-1]
            if key not in self.articles:raise KeyError(key)
            return {**self.articles[key],**self.texts[key],'article':self.articles[key]}
        if path.startswith('/v1/events/'):
            key=path.rsplit('/',1)[-1]
            if key not in self.events:raise KeyError(key)
            return self.events[key]
        if path not in {'/v1/events','/v1/graph'}:raise KeyError(path)
        events=list(self.events.values())
        if q.get('core7')=='true':
            core={'CHN','USA','JPN','KOR','AUS','CAN','MEX'}
            events=[e for e in events if e['source'] in core and e['target'] in core and e['source']!=e['target']]
        for name in ['source','target','phase','target_scope']:
            if q.get(name):events=[r for r in events if r.get(name)==q[name]]
        if q.get('measure_type'):events=[r for r in events if q['measure_type'] in r['measure_types']]
        if q.get('start'):events=[r for r in events if r.get('first_available_date') and r['first_available_date']>=q['start']]
        if q.get('end'):events=[r for r in events if r.get('first_available_date') and r['first_available_date']<=q['end']]
        if q.get('temporal_eligible')=='true':events=[r for r in events if r['temporal_eligible']]
        events.sort(key=lambda r:(r.get('first_available_date') or '',r['event_id']),reverse=True)
        if path=='/v1/graph':
            ids={e[k] for e in events for k in ['source','target']}
            return {'nodes':[n for n in self.nodes if n['id'] in ids],'edges':events,
                    'coverage':{'upstream_countries':['CHN','USA','JPN','KOR','AUS','CAN','MEX'],
                                'complete_surveillance':False,'source':'frozen_sampled_candidate_news'},
                    'risk_predictions':[],'risk_prediction_status':'not_calibrated'}
        try:offset=int(q.get('offset',q.get('cursor','0')));limit=int(q.get('limit','100'))
        except ValueError:raise ValueError('offset/limit must be integers')
        if offset<0 or not 1<=limit<=500:raise ValueError('Invalid pagination')
        return {'total':len(events),'offset':offset,'limit':limit,
                'next_cursor':str(offset+limit) if offset+limit<len(events) else None,
                'items':events[offset:offset+limit]}


def handler(store):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            u=urlparse(self.path)
            try:
                if u.path in {'/','/index.html'}:
                    payload=Path(__file__).with_name('index.html').read_bytes();kind='text/html; charset=utf-8'
                elif u.path=='/coursework-ui.js':
                    payload=Path(__file__).with_name('coursework.js').read_bytes();kind='text/javascript; charset=utf-8'
                elif u.path.startswith('/coursework/'):
                    root=(store.data_directory.parent/'coursework').resolve()
                    filename=u.path.removeprefix('/coursework/') or 'index.html'
                    candidate=(root/filename).resolve()
                    if root not in candidate.parents or not candidate.is_file() or candidate.suffix not in {'.html','.png','.json','.csv'}:
                        raise KeyError(filename)
                    payload=candidate.read_bytes()
                    kind={'.html':'text/html; charset=utf-8','.png':'image/png','.json':'application/json; charset=utf-8','.csv':'text/csv; charset=utf-8'}[candidate.suffix]
                else:
                    result=store.query(u.path,{k:v[-1] for k,v in parse_qs(u.query).items()})
                    payload=json.dumps(result,ensure_ascii=False,allow_nan=False).encode();kind='application/json; charset=utf-8'
                self.send_response(200)
            except KeyError:
                self.send_response(404);payload=b'{"error":"not_found"}';kind='application/json'
            except ValueError as exc:
                self.send_response(400);payload=json.dumps({'error':str(exc)}).encode();kind='application/json'
            self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(payload)))
            self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store')
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'")
            self.end_headers();self.wfile.write(payload)
        def log_message(self,*args):pass
    return Handler


if __name__=='__main__':
    raise SystemExit('Use the current project entry point: python run.py web')
