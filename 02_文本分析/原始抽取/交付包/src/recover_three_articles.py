"""Persist three source-read assistant adjudications after repeated API validation failures."""
import json
from datetime import datetime,timezone
from batch_extract_v2 import ROOT,rows,canonicalize
from text_recovery import recover_rot47_blocks

def main():
    folder=ROOT/'data/v2';cs={x['candidate_rank']:x for x in rows(ROOT/'data/candidates_1800.jsonl')}
    flash={r['doc_id'] for r in rows(folder/'flash_all.jsonl')};done={r['doc_id'] for r in rows(folder/'audited_all.jsonl')}
    for rank in [1025,1548,1684]:
        c=cs[rank];text=c['text'];normalized,blocks=recover_rot47_blocks(text)
        a={'action_type':'historical_reference','status':'historical','imposer':'United States government','imposer_country_iso3':'USA',
           'target_entity':None,'target_entity_type':'product','target_entity_country_iso3':None,'target_country':'China','target_country_iso3':'CHN',
           'measure_types':['trade_restriction'],'industry_or_product':[],'is_new_or_upgrade':'no','announced_date':None,'effective_date':None,
           'deadline_date':None,'date_precision':'unknown','speaker':None,'attribution':'media_narration','conditional_or_negated':False,
           'response_to_action_ids':[],'evidence':[],'confidence':'medium'}
        labels=['historical_only'];flags=[]
        if rank==1025:
            a.update(action_type='impose_or_announce',status='implemented',target_entity='Xinjiang Production and Construction Corps, Sun Jinlong and Peng Jiarui',
                     target_entity_type='mixed',target_entity_country_iso3='CHN',target_country=None,target_country_iso3=None,
                     measure_types=['uncertain'],is_new_or_upgrade='yes')
            quote=text[:text.index('The treasury department')].strip();labels=['new_policy_action']
            flags=['Economic sanctions are reported, but the exact instrument is not stated.']
        elif rank==1548:
            a.update(target_entity='Cotton and cotton-related imports from China',industry_or_product=['cotton','cotton products'],status='implemented')
            start=text.index('Cotton prices are further reacting');end=text.index('In December',start)
            quote=text[start:end].strip()
        else:
            a.update(target_entity='Japan',target_entity_type='country',target_country='Japan',target_country_iso3='JPN',measure_types=['uncertain'],date_precision='year')
            needle='was imposing stiff economic sanctions on Japan'
            idx=normalized.lower().index(needle.lower())
            quote=text[idx:idx+len(needle)]
            flags=['ROT47-encoded source blocks were decoded deterministically for interpretation; evidence offsets reference the unchanged raw body.','The historical report does not state a specific economic instrument.']
        a['evidence']=[{'quote':quote}]
        ann=canonicalize(c,{'article_labels':labels,'actions':[a],'annotation_status':'complete','quality_flags':flags})
        row={'doc_id':c['doc_id'],'candidate_rank':rank,'article_date':c['article_date'],'source_url':c['url'],'model_time_split':c['model_time_split'],
             'annotation':ann,'model':'current-assistant-source-adjudication','mode':'source_read_recovery','prompt_version':'source-adjudication-v1',
             'audit_accepted':False,'audit_notes':['Read the complete supplied source; recovered a final source-supported judgment after repeated API format/quote failures.'],
             'usage':{},'seconds':0,'attempts':0,'reasoning_effort':'source_read','completed_at':datetime.now(timezone.utc).isoformat()}
        for path,seen in [(folder/'flash_all.jsonl',flash),(folder/'audited_all.jsonl',done)]:
            if c['doc_id'] not in seen:
                with path.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False,separators=(',',':'))+'\n')
                seen.add(c['doc_id'])
        print(rank,c['article_date'],'completed',blocks,'ROT47 blocks')
if __name__=='__main__':main()
