"""Restore the fixed model input from the published metadata and raw article texts."""
import argparse
import hashlib
import json
from pathlib import Path

def main():
    root=Path(__file__).resolve().parents[1]
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=root/'data/candidates_1800.jsonl');args=p.parse_args()
    release=root/'交付包/data'
    meta={r['doc_id']:r for r in map(json.loads,(release/'articles.jsonl').read_text(encoding='utf-8').splitlines())}
    texts={r['doc_id']:r['text'] for r in map(json.loads,(release/'article_texts.jsonl').read_text(encoding='utf-8').splitlines())}
    assert set(meta)==set(texts) and len(meta)==1800
    result=[]
    for r in sorted(meta.values(),key=lambda x:x['candidate_rank']):
        text=texts[r['doc_id']];assert hashlib.sha256(text.encode()).hexdigest()==r['text_sha256']
        result.append({'doc_id':r['doc_id'],'candidate_rank':r['candidate_rank'],'title':r['title'],'url':r['source_url'],
            'article_date':r['raw_article_date'],'first_seen_at':r['first_seen_at'],'text':text,
            'quality_flags':r['upstream_quality_flags'],'model_time_split':r['source_model_time_split'],
            'event_ids':r['upstream_event_ids'],'cameo_codes':r['upstream_cameo_codes'],
            'directed_pairs':r['upstream_directed_pairs'],'candidate_stratum':r['sampling_stratum'],'source_url_keys':r['source_url_keys']})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(''.join(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n' for r in result),encoding='utf-8')
    print(json.dumps({'restored_articles':len(result),'output':str(args.output)},ensure_ascii=False))
if __name__=='__main__':main()
