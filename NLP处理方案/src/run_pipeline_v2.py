"""Concurrent two-stage extraction with immutable checkpoints and stronger audit."""
import argparse
import concurrent.futures as cf
import json
import time
from pathlib import Path
from types import SimpleNamespace
from batch_extract_v2 import ROOT, rows, process

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=20)
    parser.add_argument('--audit-workers',type=int,default=20)
    parser.add_argument('--audit-effort',default='adaptive',choices=['adaptive','none','low','high','max'])
    args=parser.parse_args()
    folder=ROOT/'data/v2';folder.mkdir(exist_ok=True)
    candidates={r['doc_id']:r for r in rows(ROOT/'data/candidates_1800.jsonl')}
    flash_path=folder/'flash_all.jsonl';audit_path=folder/'audited_all.jsonl'
    flash={r['doc_id']:r for r in rows(flash_path)}
    if not flash:
        flash={r['doc_id']:r for r in rows(folder/'flash_pilot.jsonl')}
        flash_path.write_text(''.join(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n' for r in flash.values()),encoding='utf-8')
    audited={r['doc_id']:r for r in rows(audit_path)}
    extractor=SimpleNamespace(mode='extract',model='deepseek-flash',effort='none',max_tokens=7000,retries=3)
    auditor=SimpleNamespace(mode='audit',model='deepseek-v4-pro',effort=args.audit_effort,max_tokens=14000,retries=3)
    def audit_options(draft):
        if args.audit_effort!='adaptive': return auditor
        ann=draft['annotation']; acts=ann.get('actions',[])
        complex_case=(len(acts)>=6 or 'uncertain' in ann.get('article_labels',[])
                      or any(a.get('confidence')=='low' for a in acts))
        return SimpleNamespace(mode='audit',model='deepseek-v4-pro',effort='low' if complex_case else 'none',max_tokens=14000 if complex_case else 8000,retries=3)
    began=time.monotonic();last_log=0;failed=[]
    print(json.dumps({'start':True,'articles':len(candidates),'extracted':len(flash),'audited':len(audited),'extract_workers':args.workers,'audit_workers':args.audit_workers}),flush=True)
    with flash_path.open('a',encoding='utf-8',newline='\n') as ff,audit_path.open('a',encoding='utf-8',newline='\n') as af,(folder/'pipeline_errors.jsonl').open('a',encoding='utf-8') as ef,cf.ThreadPoolExecutor(max_workers=args.workers) as ep,cf.ThreadPoolExecutor(max_workers=args.audit_workers) as ap:
        pending={}
        for doc,record in candidates.items():
            if doc in audited: continue
            if doc in flash:
                pending[ap.submit(process,record,flash[doc],audit_options(flash[doc]))]=('audit',doc)
            else:
                pending[ep.submit(process,record,None,extractor)]=('extract',doc)
        while pending:
            done,_=cf.wait(pending,timeout=10,return_when=cf.FIRST_COMPLETED)
            for fut in done:
                stage,doc=pending.pop(fut)
                try: result=fut.result()
                except Exception as exc: result={'doc_id':doc,'error':type(exc).__name__+': '+str(exc)[:200]}
                if 'annotation' not in result:
                    result['stage']=stage;ef.write(json.dumps(result,ensure_ascii=False)+'\n');ef.flush();failed.append(result)
                    continue
                stream=ff if stage=='extract' else af
                stream.write(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n');stream.flush()
                if stage=='extract':
                    flash[doc]=result
                    pending[ap.submit(process,candidates[doc],result,audit_options(result))]=('audit',doc)
                else: audited[doc]=result
            if time.monotonic()-last_log>=25 or not pending:
                state={'extracted':len(flash),'audited':len(audited),'total':len(candidates),'run_errors':len(failed),'elapsed_seconds':round(time.monotonic()-began),'pending_jobs':len(pending)}
                print(json.dumps(state),flush=True)
                (folder/'pipeline_progress.json').write_text(json.dumps(state,indent=2),encoding='utf-8')
                last_log=time.monotonic()
    summary={'extracted':len(flash),'audited':len(audited),'total':len(candidates),'run_errors':len(failed),'elapsed_seconds':round(time.monotonic()-began),'complete':len(audited)==len(candidates)}
    (folder/'pipeline_run_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary),flush=True)
    if not summary['complete']: raise SystemExit(2)

if __name__=='__main__':main()
