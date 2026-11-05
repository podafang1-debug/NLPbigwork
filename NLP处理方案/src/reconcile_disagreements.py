"""Revisit positive-to-negative disagreements without treating either model as truth."""
import concurrent.futures as cf
import hashlib
import json
from types import SimpleNamespace
import batch_extract_v2 as extraction
from batch_extract_v2 import ROOT,rows,process

EXTRA='''
SPECIAL DISAGREEMENT CHECK: the initial extractor found actions, but another pass
returned no actions. Neither is ground truth. Re-read the entire article. A specific
historical economic restriction remains eligible even when it appears inside an
earnings report, market commentary, diplomatic visit or a story on another topic.
The MAIN SUBJECT of the article is NOT an inclusion requirement. Do not require a
new action for a historical_reference. Do not require every instrument detail if a
specific official sanction designation and target are reported; use uncertain tool.
Still reject generic passing mentions with no identifiable measure or actor/target,
ordinary domestic regulation/fees/subsidies, private boycotts and visa-only measures.
Do not infer a restriction from economic effects. Correct all schema fields and
quotes as needed. Return the regular audit wrapper or a complete annotation JSON.
'''

def main():
    folder=ROOT/'data/v2';candidates={r['doc_id']:r for r in rows(ROOT/'data/candidates_1800.jsonl')}
    flash={r['doc_id']:r for r in rows(folder/'flash_all.jsonl')}
    audited={r['doc_id']:r for r in rows(folder/'audited_all.jsonl')}
    path=folder/'recall_reconciliation.jsonl';done={r['doc_id']:r for r in rows(path)}
    targets=[doc for doc,r in audited.items() if not r['annotation']['actions'] and flash[doc]['annotation']['actions']]
    extraction.AUDIT+=EXTRA
    args=SimpleNamespace(mode='audit',model='deepseek-v4-pro',effort='low',max_tokens=16000,retries=3)
    todo=[doc for doc in targets if doc not in done]
    print(json.dumps({'disagreements':len(targets),'scheduled':len(todo)}),flush=True)
    with path.open('a',encoding='utf-8') as f,(folder/'reconciliation_errors.jsonl').open('a',encoding='utf-8') as ef,cf.ThreadPoolExecutor(max_workers=20) as pool:
        jobs=[pool.submit(process,candidates[doc],flash[doc],args) for doc in todo]
        for future in cf.as_completed(jobs):
            result=future.result()
            if 'annotation' in result:
                result['reconciliation']='positive-to-negative full-context recheck'
                f.write(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n');f.flush();done[result['doc_id']]=result
            else:ef.write(json.dumps(result,ensure_ascii=False)+'\n');ef.flush()
    if set(targets)-set(done):raise RuntimeError('Some disagreement checks failed; rerun resumes remaining checks')
    merged=[done.get(doc,r) for doc,r in audited.items()]
    (folder/'reconciled_all.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n' for r in merged),encoding='utf-8')
    print(json.dumps({'documents':len(merged),'disagreement_documents':len(targets),'restored_documents':sum(bool(done[doc]['annotation']['actions']) for doc in targets)}),flush=True)

if __name__=='__main__':main()
