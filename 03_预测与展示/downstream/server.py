"""Loopback-only read-only service implementing the frozen release's query routes."""
import csv
import json
from datetime import date
from collections import Counter
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse,parse_qs

from topic_analysis.common import ROOT,read_jsonl,read_json
from .contracts import CORE,PHASES,MEASURES


class Store:
    def __init__(self):
        from research_completion.revised_release import active_data
        data=active_data()
        self.data_directory=data
        self.version=data.parent.name
        self.count_rows=None
        self.lineage_rows=None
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
            if original in q:
                if q.get(alias) and q[alias]!=q[original]:raise ValueError('参数冲突：'+original+' / '+alias)
                q[alias]=q[original]
        for field in ['start','end','as_of_date']:
            if q.get(field):
                try:parsed=date.fromisoformat(q[field])
                except ValueError:raise ValueError(field+' 必须是有效日期，格式 YYYY-MM-DD')
                if parsed.isoformat()!=q[field]:raise ValueError(field+' 日期格式必须为 YYYY-MM-DD')
        if q.get('start') and q.get('end') and q['start']>q['end']:
            raise ValueError('起始日期不能晚于结束日期')
        for field in ['source','target']:
            if q.get(field) and q[field] not in {n['id'] for n in self.nodes}:
                raise ValueError(field+' 需使用可查询国家的 ISO3 代码，例如 CHN、USA')
        if q.get('phase') and q['phase'] not in (*PHASES,'historical','context'):
            raise ValueError('phase 需为 new_or_upgrade、preparation、relief、historical 或 context')
        if q.get('measure_type') and q['measure_type'] not in MEASURES:
            raise ValueError('未知措施类型 measure_type')
        if q.get('target_scope') and q['target_scope'] not in {'country','entity_country','unresolved'}:
            raise ValueError('未知目标范围 target_scope')
        for field in ['core7','temporal_eligible']:
            if q.get(field) and q[field] not in {'true','false'}:raise ValueError(field+' 只能为 true 或 false')
        if path=='/v1/health':return {'ok':True,'events':len(self.events),'articles':len(self.articles),'mode':'loopback_read_only','data_version':self.version}
        if path=='/v1/analysis':return read_json(self.data_directory.parent/'coursework/summary.json')
        if path=='/v1/topics':return {'data_version':self.version,'items':read_json(self.data_directory.parent/'coursework/主题摘要与证据.json')}
        if path=='/v1/processing':
            from .integration import processing_summary
            return processing_summary(self.data_directory)
        if path=='/v1/count-predictions':
            from topic_analysis.common import digest
            folder=self.data_directory.parent/'count_forecast'
            evaluation=read_json(folder/'evaluation.json')
            if (evaluation['feature_input_sha256']!=digest((self.data_directory/'dyad_week_features.csv').read_bytes())
                or evaluation['input_sha256']!=digest((self.data_directory/'policy_events.jsonl').read_bytes())):
                raise ValueError('Count forecasts do not match loaded release')
            if self.count_rows is None:
                with (folder/'预测明细.csv').open(encoding='utf-8-sig') as stream:
                    self.count_rows=list(csv.DictReader(stream))
            rows=self.count_rows
            dates=sorted({r['as_of_date'] for r in rows})
            methods=sorted({r['method'] for r in rows})
            selected=q.get('as_of_date') or (dates[-1] if dates else None)
            method=q.get('method') or ('poisson_semantic_signals' if 'poisson_semantic_signals' in methods else 'poisson_llm_signals')
            if method not in methods:raise ValueError('Unknown count forecast method')
            rows=[r for r in rows if r['as_of_date']==selected and r['method']==method]
            for field in ['source','target','phase']:
                if q.get(field):rows=[r for r in rows if r[field]==q[field]]
            items=[{**r,'observed_count':int(r['observed_count']),
                'expected_observed_count':float(r['expected_observed_count']),'event_risk_probability':None} for r in rows]
            return {'data_version':self.version,'items':items,'available_dates':dates,'methods':methods,
                'status':'date_unavailable' if selected not in dates else 'ok' if items else 'no_data',
                'message':'该日期没有已生成的计数回测，请选择 available_dates 中的日期。' if selected not in dates else '该筛选条件没有记录。' if not items else '',
                'as_of_date':selected,'method':method,'horizon_days':30,
                'mode':'historical_backtest_complete_windows','target':evaluation['target'],
                'time_basis':evaluation['time_basis'],'unsupported_filters':['measure_type','start','end']}
        if path=='/v1/review-cases':return {'data_version':self.version,'items':read_jsonl(self.data_directory.parent/'coursework/立场案例.jsonl')}
        if path=='/v1/predictions':
            folder=self.data_directory.parent/'ranking';p=folder/'predictions.json'
            if p.exists():
                evaluation=read_json(folder/'evaluation.json')
                from topic_analysis.common import digest
                if evaluation.get('input_sha256')!=digest((self.data_directory/'dyad_week_features.csv').read_bytes()):
                    raise ValueError('Prediction and loaded data versions differ; rebuild predictions or restart service')
            rows=read_json(p) if p.exists() else []
            dates=sorted({r['as_of_date'] for r in rows})
            selected=q.get('as_of_date') or (dates[-1] if dates else None)
            if q.get('as_of_date'):rows=[r for r in rows if r['as_of_date']==q['as_of_date']]
            else:
                latest=max((r['as_of_date'] for r in rows),default='')
                rows=[r for r in rows if r['as_of_date']==latest]
            for name,field in [('source','imposer_country_iso3'),('target','target_country_iso3')]:
                if q.get(name):rows=[r for r in rows if r[field]==q[name]]
            return {'data_version':self.version,'items':rows,'available_dates':dates,
                'as_of_date':selected,'status':'date_unavailable' if selected not in dates else 'ok' if rows else 'no_data',
                'message':'该日期没有已生成的排序，请选择 available_dates 中的日期。' if selected not in dates else '该筛选条件没有排序记录。' if not rows else '',
                'unsupported_filters':['phase','measure_type','start','end'],
                'risk_prediction_status':'not_calibrated','note':'Only experimental observation-ranking scores; risk_next30d is null.'}
        if path.startswith('/v1/articles/'):
            key=path.rsplit('/',1)[-1]
            if key not in self.articles:raise KeyError(key)
            if self.lineage_rows is None:
                file=self.data_directory/'lineage.jsonl'
                self.lineage_rows={r['doc_id']:r for r in read_jsonl(file)} if file.exists() else {}
            return {**self.articles[key],**self.texts[key],'article':self.articles[key],
                'lineage':self.lineage_rows.get(key)}
        if path.startswith('/v1/events/'):
            key=path.rsplit('/',1)[-1]
            if key not in self.events:raise KeyError(key)
            return self.events[key]
        if path not in {'/v1/events','/v1/graph'}:raise KeyError(path)
        events=list(self.events.values())
        if q.get('core7')=='true':
            core=CORE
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
            try:self.end_headers();self.wfile.write(payload)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        def log_message(self,*args):pass
    return Handler


if __name__=='__main__':
    raise SystemExit('Use the current project entry point: python run.py web')
