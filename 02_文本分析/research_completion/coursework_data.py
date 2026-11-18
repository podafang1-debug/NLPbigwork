"""Source-read coursework resolutions. No model service is used here."""
import copy
import re
from collections import defaultdict
from .attitudes import OUT
from topic_analysis.common import ROOT,read_json,read_jsonl,digest


def resolve(actions, articles, texts):
    index={r['audit_doc_id']:r['doc_id'] for r in read_json(OUT/'assistant_audit/document_index.json')}
    authored={r['doc']:r for r in read_json(OUT/'assistant_audit/已阅读原文判断.json')}
    by_id={a['action_id']:a for a in actions};by_doc={a['doc_id']:a for a in articles}
    dispositions=[]
    for r in read_jsonl(OUT/'assistant_audit/text_review.jsonl'):
        a=by_id[r['action_id']];j=r['judgment']
        a['coursework_review']={k:j[k] for k in ['authentic','direction','phase','quality','note']}
        a['coursework_review']['source']='current_assistant_direct_reading'
        decision='retain_with_source_review'
        if j['authentic']=='no' or j['direction']=='uncertain' or j['phase']=='uncertain':
            a['analysis_eligible']=False;a['graph_eligible']=False;a['event_id']=None
            a['graph_exclusion_reasons']=sorted(set(a.get('graph_exclusion_reasons',[])+['coursework_review_exclusion']))
            decision='exclude_directional_policy_computation'
        elif j['authentic']=='uncertain':
            decision='retain_background_only_existing_graph_exclusion'
            # Unspecified instruments are retained as uncertain background, never upgraded to a new event.
            if not a['graph_eligible']:a['analysis_eligible']=False
        dispositions.append({'action_id':a['action_id'],'doc_id':a['doc_id'],'audit_doc_id':j['doc'],
                             'decision':decision,'review':a['coursework_review']})

    def add(doc, quote, source, target, entity, tools, phase, action_type, status, date=None, graph=False, **extra):
        doc_id=index[doc];article=by_doc[doc_id];raw=texts[doc_id]['text'];start=raw.index(quote)
        template=copy.deepcopy(next(a for a in actions if a['doc_id']==doc_id))
        aid='act_'+digest(['coursework-source-addition-v1',doc_id,quote,source,target])[:20]
        template.update(action_id=aid,source_country=source,target_country_code=target,target_scope='country',
                        phase=phase,graph_eligible=graph,analysis_eligible=True,event_id=None,original_event_id=None,
                        graph_exclusion_reasons=[] if graph else ['historical_or_enforcement_not_new_policy'],
                        label_type='current_assistant_direct_reading',assistant_review_change='课程收尾原文补抽取')
        template['action']={
            'action_type':action_type,'status':status,'imposer':source,'imposer_country_iso3':source,
            'target_entity':entity,'target_entity_type':'product' if phase!='historical' else 'mixed',
            'target_entity_country_iso3':target,'target_country':target,'target_country_iso3':target,
            'measure_types':tools,'industry_or_product':extra.pop('products',[]),'is_new_or_upgrade':'no',
            'announced_date':date,'effective_date':None,'deadline_date':None,'date_precision':'day' if date else 'unknown',
            'speaker':extra.pop('speaker',None),'attribution':extra.pop('attribution','media_narration'),
            'conditional_or_negated':False,'response_to_action_ids':[],
            'evidence':[{'quote':quote,'start':start,'end':start+len(quote)}],'confidence':'high'}
        template.update(extra);actions.append(template)
        return aid

    candidate=[]
    quote=authored['D011']['missing_quote']
    aid=add('D011',quote,'CAN','USA','electricity exports to the United States',['energy_or_resources'],
            'preparation','threaten','proposed',graph=True,government_level='provincial',speaker='Doug Ford',attribution='official',products=['electricity'])
    candidate.append({'audit_doc_id':'D011','decision':'added_preparation','action_ids':[aid],
                      'reason':'安大略省长的电力出口中断建议，记省级准备信号；不计已实施或联邦新增政策。'})
    quote='And on July 1, U.S. Customs and Border Protection announced that the agency had seized 13 tons of products which had originated from Xinjiang and appeared to be made of human hair.'
    aid=add('D018',quote,'USA','CHN','products originating from Xinjiang',['trade_restriction'],
            'historical','historical_reference','historical',date='2020-07-01',products=['human hair products'],
            occurrence_kind='enforcement_of_existing_restriction')
    candidate.append({'audit_doc_id':'D018','decision':'added_historical_enforcement','action_ids':[aid],
                      'reason':'7月1日海关扣押属既有措施执法线索；不是本文新宣布的限制，不进入新增政策图和正例。'})
    a=by_id['act_b61ecdfd61f12bd4024a'];a['phase']='relief';a['action']['action_type']='ease_or_exempt'
    a['action']['status']='modified';a['graph_eligible']=False;a['event_id']=None
    a['graph_exclusion_reasons']=['historical_interval_relief_not_new_announcement']
    a['assistant_review_change']='已解除多类壁垒的历史区间汇总，阶段改relief，不臆造当日报道的新解除事件。'
    quote='Relations tumbled over Australian legislation that banned covert foreign interference in Australian politics, the exclusion of Chinese-owned telecommunications giant Huawei from rolling out the national 5G network due to security concerns, and Australia’s call for an independent investigation into the causes of and responses to the COVID-19 pandemic.'
    aid=add('D025',quote,'AUS','CHN','Huawei participation in the Australian 5G network',['trade_restriction'],
            'historical','historical_reference','historical',products=['5G network participation'])
    candidate.append({'audit_doc_id':'D025','decision':'corrected_relief_and_added_historical_access_ban',
                      'action_ids':[a['action_id'],aid],'reason':'解除线索已在原动作中，修正阶段；补充华为历史准入禁令。两者均无新公告日，不计当日新增政策。'})

    quality=[];derived=[]
    excluded_patterns=('duplicated','concatenated','partial_paywall','short_excerpt','unrelated_leading','recommendation_snippets','title_body_frame')
    for key,j in authored.items():
        if 'quality' not in j:continue
        doc=index[key];article=by_doc[doc];raw=texts[doc]['text'];seen=set();parts=[];changes=[]
        for line in raw.splitlines(keepends=True):
            text=line.strip()
            if text in {'Recommended Videos','Loading','Loading...','Advertisement'} or text.startswith('This copy is for your personal, non-commercial use only.'):
                changes.append('removed_site_boilerplate');continue
            if len(text)>60 and text in seen:changes.append('removed_exact_duplicate_paragraph');continue
            seen.add(text);parts.append(line)
        excluded=any(token in j['quality'] for token in excluded_patterns)
        article['coursework_quality']={'finding':j['quality'],'reviewed':True,'exclude_from_clean_topic_statistics':excluded,
                                      'source':'current_assistant_direct_reading'}
        derived.append({'doc_id':doc,'analysis_text':''.join(parts),'original_text_sha256':digest(raw),
                        'purpose':'Derived reading view; citations always use unchanged original text.',
                        'transformations':sorted(set(changes)),'excluded_from_clean_topics':excluded})
        if changes or excluded:quality.append({'doc_id':doc,'audit_doc_id':key,'finding':j['quality'],
                                               'excluded_from_clean_topics':excluded,'transformations':sorted(set(changes)),'note':j['note']})
    groups=defaultdict(list)
    for a in actions:groups[a['doc_id']].append(a)
    for article in articles:
        group=groups[article['doc_id']]
        article['action_count']=len(group)
        article['coursework_eligible_action_count']=sum(a.get('analysis_eligible',True) for a in group)
    return {'candidate_dispositions':candidate,'text_dispositions':dispositions,'quality_dispositions':quality,
            'derived_texts':derived,'review_source':'current_assistant_direct_reading','external_model_calls':0}
