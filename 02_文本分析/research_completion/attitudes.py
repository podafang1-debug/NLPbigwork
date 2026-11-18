"""Local embedding prototypes and transparent strength rubric, pending human validation."""
from collections import Counter
from pathlib import Path
import re

import numpy as np

from topic_analysis.common import ROOT, digest, read_json, read_jsonl, write_csv, write_json, write_jsonl

OUT = ROOT / '02_文本分析/分析结果/研究框架补全'
ANCHORS = {
    'sentiment': {
        'negative': ['The text expresses anger, criticism, concern and harmful consequences.',
                     'The report describes fear, losses, conflict and deterioration.'],
        'neutral': ['The text neutrally reports facts and policy announcements.',
                    'The report provides factual information without emotional evaluation.'],
        'positive': ['The text expresses approval, optimism, relief and beneficial consequences.',
                     'The report welcomes cooperation, agreement and improvement.']},
    'stance': {
        'support': ['The speaker supports imposing these economic restrictions on the target.',
                    'The speaker welcomes sanctions and argues these restrictions are justified.'],
        'oppose': ['The speaker opposes these economic restrictions and calls for their removal.',
                   'The speaker condemns sanctions as unjustified and damaging.'],
        'descriptive': ['The text reports the economic restrictions without expressing support or opposition.',
                        'The report states who imposed which measure on whom without evaluating it.']}}


def prototype_scores(vectors, anchors, labels, margin=.025):
    """Similarity margin is an abstention heuristic, never a class probability."""
    scores = vectors @ anchors.T
    result = []
    for row in scores:
        order = np.argsort(row)
        best, second = int(order[-1]), int(order[-2])
        gap = float(row[best] - row[second])
        result.append({'proposal': labels[best], 'label': labels[best] if gap >= margin else 'uncertain',
                       'margin': gap, 'cosine_scores': {k: float(v) for k, v in zip(labels, row)},
                       'is_probability': False})
    return result


def strength(action, quote):
    """A discussion rubric for restriction form; not monetary or causal impact."""
    tools = action.get('measure_types', [])
    if action.get('conditional_or_negated'):
        return {'level_proposal': None, 'reason': 'conditional_or_negated', 'rubric': 'form_v1'}
    if re.search(r'\b(?:all (?:trade|imports|exports)|comprehensive (?:trade )?(?:embargo|sanctions)|total trade embargo)\b', quote, re.I):
        level, reason = 3, 'explicit_comprehensive_restriction_phrase'
    elif set(tools) & {'financial_or_asset_freeze', 'export_control_or_entity_list', 'trade_restriction', 'investment'}:
        level, reason = 2, 'binding_restriction_form_scope_and_exceptions_require_review'
    elif 'tariff' in tools:
        level, reason = 1, 'price_increasing_instrument_rate_and_impact_not_inferred'
    else:
        level, reason = None, 'insufficient_instrument_detail'
    return {'level_proposal': level, 'reason': reason, 'rubric': 'form_v1'}


def stance_guard(score, quote, attribution):
    """Do not equate imposing restrictions with supporting their legitimacy."""
    tool=r'(?:sanctions?|tariffs?|restrictions?|embargo(?:es)?|export controls?|these measures)'
    support=r'(?:support(?:s|ed)?|welcom(?:e|es|ed)|endors(?:e|es|ed)|justified|necessary)'
    oppose=r'(?:oppos(?:e|es|ed)|condemn(?:s|ed)?|unjustified|unacceptable|criticiz(?:e|es|ed)|criticis(?:e|es|ed))'
    matches={}
    for label,verb in [('support',support),('oppose',oppose)]:
        pattern=r'\b'+verb+r'\b[^.!?\n]{0,65}\b'+tool+r'\b|\b'+tool+r'\b[^.!?\n]{0,45}\b'+verb+r'\b'
        matches[label]=[m.group() for m in re.finditer(pattern,quote,re.I)]
    result={**score,'explicit_evaluation_cues':matches,'raw_embedding_label':score['label']}
    if matches['support'] and matches['oppose']:
        result.update(label='uncertain',guard_reason='conflicting_or_multiple_attributions_require_review')
    elif score['label'] in {'support','oppose'} and not matches[score['label']]:
        result.update(label='uncertain',guard_reason='imposition_or_tool_similarity_is_not_explicit_stance')
    elif score['label']=='descriptive' and (matches['support'] or matches['oppose']):
        result.update(label='uncertain',guard_reason='embedding_cue_disagreement')
    else:
        result['guard_reason']='explicit_cue_and_embedding_agreement_or_abstention'
    result['boundary']='Lexical cue check is not entailment or reliable speaker-target resolution; human review required.'
    return result


def run():
    from topic_analysis.models import SemanticEncoder
    data = ROOT / '02_文本分析/原始抽取/交付包/data'
    articles = read_jsonl(data / 'articles.jsonl')
    texts = {r['doc_id']: r for r in read_jsonl(data / 'article_texts.jsonl')}
    actions = read_jsonl(data / 'policy_actions.jsonl')
    cfg = read_json(ROOT / '02_文本分析/分析结果/主题分析_全量/effective_config.json')
    encoder = SemanticEncoder(cfg)
    article_results = []
    # Reuse cached full-document vectors; newly encountered bodies are chunked, never silently truncated.
    for pos in range(0, len(articles), 60):
        batch = articles[pos:pos+60]
        vectors, _ = encoder.encode([texts[a['doc_id']].get('display_text') or texts[a['doc_id']]['text'] for a in batch])
        labels = list(ANCHORS['sentiment'])
        prototypes = np.asarray([encoder.encode(ANCHORS['sentiment'][label])[0].mean(axis=0) for label in labels])
        prototypes /= np.linalg.norm(prototypes, axis=1, keepdims=True)
        for a, score in zip(batch, prototype_scores(vectors, prototypes, labels)):
            article_results.append({'doc_id': a['doc_id'], 'available_date': a['available_date'],
                                    'sentiment': score, 'annotation_origin': 'local_embedding_prototype',
                                    'human_verified': False})
        write_jsonl(OUT / 'attitudes/article_sentiment.jsonl', article_results)
        print(f'Sentiment {min(pos+60,len(articles))}/{len(articles)}', flush=True)
    labels = list(ANCHORS['stance'])
    prototypes = np.asarray([encoder.encode(ANCHORS['stance'][label])[0].mean(axis=0) for label in labels])
    prototypes /= np.linalg.norm(prototypes, axis=1, keepdims=True)
    results = []
    for pos in range(0, len(actions), 60):
        batch = actions[pos:pos+60]
        quote_texts = []
        for a in batch:
            for q in a['action']['evidence']:
                raw = texts[a['doc_id']]['text']
                if raw[q['start']:q['end']] != q['quote']:
                    raise ValueError('Source quote mismatch')
            quote_texts.append('\n'.join(q['quote'] for q in a['action']['evidence']))
        scores = prototype_scores(encoder.encode(quote_texts)[0], prototypes, labels)
        for a, quote, score in zip(batch, quote_texts, scores):
            score=stance_guard(score,quote,a['action'].get('attribution'))
            results.append({'action_id': a['action_id'], 'doc_id': a['doc_id'], 'source_country': a['source_country'],
                            'target_country_code': a['target_country_code'], 'target_scope': a['target_scope'],
                            'phase': a['phase'], 'speaker': a['action'].get('speaker'),
                            'attribution': a['action'].get('attribution'),
                            'stance_toward_this_action': score, 'strength': strength(a['action'], quote),
                            'evidence': a['action']['evidence'], 'annotation_origin': 'local_embedding_and_explicit_rubric',
                            'human_verified': False,
                            'boundary': 'Stance concerns the quoted statement, not the journalist or an entire country; rubric level is not effect size.'})
        write_jsonl(OUT / 'attitudes/action_attitudes.jsonl', results)
        print(f'Stance/strength {min(pos+60,len(actions))}/{len(actions)}', flush=True)
    write_csv(OUT / 'attitudes/文章情感.csv', [{'doc_id': r['doc_id'], **r['sentiment']} for r in article_results])
    write_csv(OUT / 'attitudes/动作立场与强度.csv', [{k: r[k] for k in ['action_id','doc_id','source_country','target_country_code','target_scope','phase','speaker','attribution']}
                                               | {'stance': r['stance_toward_this_action']['label'],
                                                  'stance_proposal': r['stance_toward_this_action']['proposal'],
                                                  'stance_margin': r['stance_toward_this_action']['margin'],
                                                  **r['strength']} for r in results])
    write_json(OUT / 'attitudes/manifest.json', {'articles': len(article_results), 'actions': len(results),
        'model': encoder.identity, 'anchor_sha256': digest(ANCHORS), 'anchors': ANCHORS,
        'sentiment_labels': dict(Counter(r['sentiment']['label'] for r in article_results)),
        'stance_labels': dict(Counter(r['stance_toward_this_action']['label'] for r in results)),
        'strength_levels': dict(Counter(str(r['strength']['level_proposal']) for r in results)),
        'margin_threshold': .025, 'threshold_tuned_on_test': False,
        'stance_guard':'Explicit policy evaluation cues required for support/oppose; conflicting cues or disagreement abstain.',
        'validated_classifier': False, 'human_accuracy': None,
        'boundary': 'Exploratory zero-shot similarity and transparent rubric. Neither pretrained embeddings nor ordinal proposals establish correctness.'})
    print(OUT / 'attitudes', flush=True)


if __name__ == '__main__':
    import sys
    runtime = ROOT / '.gpu_runtime'
    if runtime.is_dir():
        sys.path.insert(0, str(runtime))
    run()
