from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[1]
def rows(name):return [json.loads(x) for x in (ROOT/'data'/name).read_text(encoding='utf-8').splitlines() if x]
events=rows('policy_events.jsonl')
texts={r['doc_id']:r['text'] for r in rows('article_texts.jsonl')}
print('events',len(events))
if events:
    e=events[0]
    print(e['event_id'],e['source'],'->',e['target'],e['phase'],e['target_scope'])
    ev=e['evidence'][0];q=ev['quotes'][0]
    assert texts[ev['doc_id']][q['start']:q['end']]==q['quote']
    print(q['quote'])
