"""Adapt the verified upstream supplement without rewriting its frozen labels."""
import copy
import importlib.util
import sys
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlparse

from topic_analysis.common import ROOT,read_json,read_jsonl,write_json,write_jsonl,digest

SUPPLEMENT=ROOT/'02_文本分析/全量补标'
LEGACY_TOPICS=ROOT/'02_文本分析/分析结果/主题分析_全量'


def topic_root(data=None):
    if data is None:
        from .revised_release import active_data
        data=active_data()
    manifest=read_json(Path(data).parent/'manifest.json')
    return ROOT/manifest['topic_directory'].replace('\\','/') if manifest.get('topic_directory') else LEGACY_TOPICS


def topic_input_signature(data, portable=True):
    data=Path(data)
    base=read_json(LEGACY_TOPICS/'effective_config.json')
    parameters={k:base[k] for k in ['model','model_revision','max_seq_length','seed','selected_k','segment_chars',
                                  'evidence_context_chars','min_cluster_size','mask_countries','experiments','max_features','svd_components']}
    parameters.update(scope='all-english-full-text-v1',torch_dtype='bfloat16')
    implementations=[(name,digest((ROOT/'03_预测与展示/topic_analysis'/name).read_bytes().replace(b'\r\n',b'\n') if portable else (ROOT/'03_预测与展示/topic_analysis'/name).read_bytes())) for name in ['models.py','experiments.py','corpus.py']]
    return digest([parameters,implementations,[(name,digest((data/name).read_bytes())) for name in ['articles.jsonl','article_texts.jsonl','policy_actions.jsonl']]])


def reusable_topics(data):
    signature=topic_input_signature(data)
    for folder in sorted((ROOT/'02_文本分析/分析结果/主题分析_全语料').glob('*')):
        marker=folder/'audit/input_manifest.json'
        if marker.exists():
            info=read_json(marker)
            if info.get('portable_clustering_input_sha256')==signature or info.get('clustering_input_sha256')==signature:return folder
            if info.get('clustering_input_sha256')==topic_input_signature(data,portable=False):
                # Verified same code and data: register the newline-independent identity.
                info['portable_clustering_input_sha256']=signature
                write_json(marker,info)
                return folder
    return None


def append_supplement(articles,texts,actions):
    import hashlib
    import subprocess
    if not (SUPPLEMENT/'candidates_remaining.jsonl').exists():
        subprocess.run([sys.executable,str(SUPPLEMENT/'restore_supplement.py')],check=True)
    for name,expected in read_json(SUPPLEMENT/'数据包/manifest.json')['files'].items():
        if hashlib.sha256((SUPPLEMENT/name).read_bytes()).hexdigest()!=expected['sha256']:
            raise ValueError('Frozen supplement checksum mismatch: '+name)
    candidates=read_jsonl(SUPPLEMENT/'candidates_remaining.jsonl')
    annotations=read_jsonl(SUPPLEMENT/'程序判别/annotations_supplement.jsonl')
    extra_actions=read_jsonl(SUPPLEMENT/'程序判别/policy_actions_supplement.jsonl')
    by_ann={r['doc_id']:r for r in annotations}
    if {r['doc_id'] for r in candidates}!=set(by_ann):raise ValueError('Supplement annotation coverage mismatch')
    if set(texts)&set(by_ann):raise ValueError('Original/supplement documents overlap')
    source=ROOT/'02_文本分析/原始抽取/src'
    sys.path.insert(0,str(source))
    try:
        spec=importlib.util.spec_from_file_location('full_source_meta',source/'build_delivery.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    finally:sys.path.remove(str(source))
    by_doc=defaultdict(list)
    for a in extra_actions:by_doc[a['doc_id']].append(a)
    with (ROOT/'02_文本分析/原始抽取/交付包/data/graph_nodes.csv').open(encoding='utf-8-sig') as stream:
        names={r['id'] for r in __import__('csv').DictReader(stream)}
    for c in candidates:
        meta=module.article_meta(c);kind=c['evidence_kind']
        meta.update(article_labels=by_ann[c['doc_id']]['annotation']['article_labels'],
                    action_count=len(by_doc[c['doc_id']]),evidence_kind=kind,language=c.get('language','unknown'),
                    annotation_origin=by_ann[c['doc_id']].get('provenance',{}))
        if kind!='full_text':
            meta['temporal_eligible']=False;meta['temporal_quality_flags'].append('limited_text_evidence')
        articles.append(meta);texts[c['doc_id']]={'doc_id':c['doc_id'],'text':c['text'],
            'display_text':c['text'],'evidence_kind':kind,'text_sha256':meta['text_sha256']}
        for a in by_doc[c['doc_id']]:
            a=copy.deepcopy(a);a.update(available_date=meta['available_date'],publication_date=meta['publication_date'],
                temporal_eligible=meta['temporal_eligible'],temporal_quality_flags=meta['temporal_quality_flags'],
                event_id=None,analysis_eligible=True)
            detail=a['action'];direct=detail.get('target_country_iso3');entity=detail.get('target_entity_country_iso3')
            a['target_scope']='entity_country' if entity and detail['target_entity_type'] in {'person','entity_or_company'} else 'country' if direct else 'unresolved'
            a['target_country_code']=entity if a['target_scope']=='entity_country' else direct
            reasons=[]
            if a['source_country'] not in names or a['target_country_code'] not in names:reasons.append('outside_graph_scope_or_unknown')
            if a['source_country']==a['target_country_code']:reasons.append('self_dyad')
            if a['phase'] not in {'new_or_upgrade','preparation','relief'}:reasons.append('historical_or_context_only')
            if detail['conditional_or_negated']:reasons.append('conditional_or_negated')
            if detail['confidence']=='low':reasons.append('low_evidence_confidence')
            if not detail['measure_types'] or detail['measure_types']==['uncertain']:reasons.append('economic_instrument_not_specified')
            if kind!='full_text':reasons.append('limited_text_evidence')
            if detail.get('announced_date') and meta['publication_date'] and detail['announced_date']>meta['publication_date']:
                reasons.append('announcement_date_after_article')
            a.update(graph_eligible=not reasons,graph_exclusion_reasons=reasons)
            for q in detail['evidence']:
                if c['text'][q['start']:q['end']]!=q['quote']:raise ValueError('Supplement quote mismatch')
            actions.append(a)
    if len({a['action_id'] for a in actions})!=len(actions):raise ValueError('Duplicate combined action IDs')
    return annotations


def prepare_topics(data):
    """Prepare all eligible full texts; limited evidence remains in the full data."""
    data=Path(data)
    out=topic_root(data)
    cfg=read_json(LEGACY_TOPICS/'effective_config.json')
    cfg.update(output=str(out),release=str(data.parent),sample_size=0,scope='all',
               cache_directory=str(ROOT/'02_文本分析/分析结果/.topic_cache'),batch_size=64,encode_group_size=64,resume_completed=True,torch_dtype='bfloat16',
               robustness_refits=False,seeds=[cfg['seed']],k_values=[cfg['selected_k']],bootstrap_repeats=50)
    if (out/'acceptance.json').exists():
        write_json(out/'effective_config.json',cfg)
        return out
    articles=read_jsonl(data/'articles.jsonl');texts={r['doc_id']:r['text'] for r in read_jsonl(data/'article_texts.jsonl')}
    old={r['doc_id']:r for r in read_jsonl(LEGACY_TOPICS/'prepared/articles.jsonl')}
    actions=read_jsonl(data/'policy_actions.jsonl');by_doc=defaultdict(list)
    for a in actions:
        if a.get('analysis_eligible',True):by_doc[a['doc_id']].append(a)
    selected=[];excluded=[]
    from topic_analysis.corpus import language
    for a in articles:
        text=texts[a['doc_id']];lang=a.get('language') or old.get(a['doc_id'],{}).get('language') or language(text)
        reason=None
        if a.get('evidence_kind','full_text')!='full_text':reason='limited_evidence'
        elif lang!='en':reason='not_english'
        elif len(text.strip())<100:reason='short_text'
        elif a.get('coursework_quality',{}).get('exclude_from_clean_topic_statistics'):reason='reviewed_quality_exclusion'
        if reason:excluded.append({'doc_id':a['doc_id'],'reason':reason});continue
        aa=by_doc[a['doc_id']];quotes=[{**q,'action_id':x['action_id']} for x in aa for q in x['action']['evidence']]
        selected.append({**a,'text':text,'raw_text':text,'language':lang,'source':urlparse(a['source_url']).netloc,
            'year':a['available_date'][:4] if a['available_date'] else 'unknown','quotes':quotes,
            'near_group':a['doc_id'],'analysis_group':a['doc_id'],
            'dyads':sorted({x['source_country']+'->'+x['target_country_code'] for x in aa if x['source_country'] and x['target_country_code']}),
            'measure_types':sorted({t for x in aa for t in x['action']['measure_types']}),
            'phases':sorted({x['phase'] for x in aa}),'event_ids':sorted({x['event_id'] for x in aa if x['event_id']})})
    write_jsonl(out/'prepared/articles.jsonl',selected)
    write_jsonl(out/'prepared/events.jsonl',read_jsonl(data/'policy_events.jsonl'))
    write_json(out/'effective_config.json',cfg)
    write_json(out/'audit/input_manifest.json',{'counts':{'input':len(articles),'eligible':len(selected),'selected':len(selected)},
        'selection':'All English full-text documents; no action/relevance prefilter or random subsampling.',
        'data_version':data.parent.name,'clustering_input_sha256':topic_input_signature(data),'portable_clustering_input_sha256':topic_input_signature(data),'excluded':excluded})
    return out


def attitude_proposals(data,out):
    """Extend exploratory prototypes using the new full-corpus embeddings."""
    import numpy as np
    from .attitudes import ANCHORS,prototype_scores,stance_guard
    from topic_analysis.models import SemanticEncoder
    from topic_analysis.analysis import refresh_action_links
    out=Path(out);target=out/'attitude_proposals'
    if (target/'complete.json').exists():return target
    cfg=read_json(out/'effective_config.json');encoder=SemanticEncoder(cfg)
    def anchors(kind):
        labels=list(ANCHORS[kind]);vectors=np.asarray([encoder.encode(ANCHORS[kind][label])[0].mean(axis=0) for label in labels])
        return labels,vectors/np.linalg.norm(vectors,axis=1,keepdims=True)
    docunits=read_jsonl(out/'experiments/semantic_document/units.jsonl')
    features=np.load(out/'experiments/semantic_document/features.npy',allow_pickle=False)
    labels,prototypes=anchors('sentiment')
    sentiment=[{'doc_id':u['doc_id'],'sentiment':score,'annotation_origin':'full_corpus_embedding_prototype','human_verified':False}
               for u,score in zip(docunits,prototype_scores(features,prototypes,labels))]
    actions=read_jsonl(Path(data)/'policy_actions.jsonl');by_id={a['action_id']:a for a in actions}
    units=refresh_action_links(read_jsonl(out/'experiments/semantic_evidence/units.jsonl'),actions)
    vectors=np.load(out/'experiments/semantic_evidence/features.npy',allow_pickle=False)
    pieces=defaultdict(list)
    for u,v in zip(units,vectors):
        for aid in u['action_ids']:pieces[aid].append(v)
    ids=sorted(pieces);pooled=np.asarray([np.mean(pieces[aid],axis=0) for aid in ids])
    pooled/=np.maximum(np.linalg.norm(pooled,axis=1,keepdims=True),1e-12)
    labels,prototypes=anchors('stance');stances=[]
    for aid,score in zip(ids,prototype_scores(pooled,prototypes,labels)):
        a=by_id[aid];quote='\n'.join(q['quote'] for q in a['action']['evidence'])
        score=stance_guard(score,quote,a['action'].get('attribution'))
        stances.append({'action_id':aid,'doc_id':a['doc_id'],'stance_toward_this_action':score,
            'annotation_origin':'full_corpus_embedding_and_explicit_cue_prototype','human_verified':False,'stance_reviewed':False})
    write_jsonl(target/'article_sentiment.jsonl',sentiment);write_jsonl(target/'action_attitudes.jsonl',stances)
    write_json(target/'complete.json',{'sentiment_scored':len(sentiment),'stance_scored':len(stances),
        'source':'Full-corpus document/evidence vectors; exploratory, not independent reviewed labels.'})
    return target
