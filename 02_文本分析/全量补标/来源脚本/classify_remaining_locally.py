"""Classify the remaining corpus and index all source records without model API calls."""

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from baseline_diagnostic import model as relevance_model
from build_delivery import COUNTRIES, article_meta, day, phase, uid, write_jsonl
from prepare_corpus import canonical_url, read_jsonl
from prepare_expansion import ROOT, SOURCE, WORK
from run_llm_extract import validate_annotation

MEASURES = {
    'trade_restriction': r'\b(?:embargo\w*|(?:import|export|trade) (?:ban\w*|restrictions?|prohibitions?)|'
                         r'ban\w* (?:on |the )?(?:imports?|exports?|trade))\b|禁运|禁止(?:进口|出口)|进出口限制',
    'tariff': r'\b(?:tariffs?|anti[- ]dumping dut(?:y|ies)|import dut(?:y|ies)|customs dut(?:y|ies))\b|关税|反倾销税',
    'financial_or_asset_freeze': r'\b(?:asset[- ]freez\w*|freez\w* (?:the |their )?assets?|'
                                 r'frozen assets?|financial sanctions?|blocked transactions?|payment restrictions?)\b|冻结资产|资产冻结|金融制裁|禁止交易',
    'export_control_or_entity_list': r'\b(?:export controls?|entity list|trade blacklist|'
                                     r'export licen[cs]e (?:denial|restrictions?))\b|出口管制|实体清单|限制出口许可',
    'investment': r'\b(?:investment (?:ban\w*|restrictions?)|forced divestment|'
                  r'ban\w* (?:on |foreign )?investment)\b|投资禁令|投资限制|强制撤资',
    'energy_or_resources': r'\b(?:oil|gas|coal|energy|fuel) (?:embargo|export ban|import ban|sanctions)\b|石油禁运|能源制裁',
    'shipping_or_transport': r'\b(?:shipping sanctions|port ban|ban\w* (?:on )?(?:vessels|ships) from)\b|航运制裁|禁止船舶入港',
    'uncertain': r'\b(?:economic sanctions?|sanctions?|sanctioned|sanciones|sanktionen|sankc(?:ii|iy))\b|制裁|제재|санкци\w*',
}
TOOLS = {key: re.compile(value, re.I) for key, value in MEASURES.items()}
POLICY = re.compile('|'.join(f'(?:{value})' for value in MEASURES.values()), re.I)
CLAUSE_BREAK = re.compile(r'(?<=[!?。！？；])\s*|(?<![A-Z])(?<=\.)\s+(?=[“"A-Z0-9])|\r?\n+')
NON_ECONOMIC = re.compile(r'\b(?:visa[- ]only|visa bans?|sports sanctions?|athletic sanctions?|'
                          r'disciplinary sanctions?|sanctioned by (?:fifa|the ncaa)|'
                          r'criminal sanctions?|sanctioned events?|court[- ]imposed sanctions?)\b|纪律处分|体育制裁|签证禁令', re.I)
CONDITIONAL = re.compile(r'\b(?:if|might|could|potential|possible|hypothetical|'
                         r'no plans? to|will not|would not|denied|did not|has not|not impose)\b|如果|或将|可能|否认|不会|尚未', re.I)
HISTORY = re.compile(r'\b(?:previously|years? ago|at the time|under the previous|'
                     r'was originally|had already)\b|此前|曾经|早在|多年前', re.I)
TRIGGERS = {
    ('suspend_or_remove', 'removed'): r'\b(?:lift(?:s|ed|ing)?|repeal\w*|rescind\w*|remove[ds]?|withdrawn)\b|解除|取消|撤销',
    ('ease_or_exempt', 'exempted'): r'\b(?:waiv\w+|exempt\w*|loosen\w*|ease[ds]?)\b|豁免|放宽',
    ('modify_or_delay', 'delayed'): r'\b(?:delay\w*|postpone\w*|defer\w*)\b|延后|推迟',
    ('expand_or_extend', 'expanded'): r'\b(?:expand\w*|extend\w*|tighten\w*|increase[ds]?|rais(?:e|es|ed|ing))\b|扩大|加码|提高',
    ('threaten', 'threatened'): r'\b(?:threaten\w*|warn(?:s|ed|ing)?|will impose|vow\w* to)\b|威胁|警告|将实施|将征收',
    ('propose_or_review', 'proposed'): r'\b(?:propos\w+|consider\w*|plan\w* to|call\w* for)\b|拟议|考虑|计划',
    ('investigate', 'investigated'): r'\b(?:investigat\w*|review\w*)\b|调查|审查',
    ('impose_or_announce', 'announced'): r'\b(?:announc\w+|unveil\w*|introduc\w+)\b|宣布|发布|公布',
    ('impose_or_announce', 'implemented'): r'\b(?:impos\w+|enact\w*|implement\w*|levied|levies|'
                                           r'sanctioned|froze|blocked|banned|prohibited|entered into force)\b|'
                                           r'实施|施加|征收|加征|冻结|禁止|生效',
}
ACTION_PATTERNS = [(label, re.compile(pattern, re.I)) for label, pattern in TRIGGERS.items()]
DATE = re.compile(r'(?<!\d)(20\d{2}|19\d{2})[-年](\d{1,2})[-月](\d{1,2})日?(?!\d)')
TARGET_CONTEXT = re.compile(r'\b(?:against|target(?:s|ed|ing)?|on|from|to)\b|针对|对|向', re.I)
ENTITY = re.compile(r'\b(?:firms?|companies|company|banks?|corporation|entities|'
                    r'businesses|officials?|individuals?|exporters?|importers?)\b|企业|公司|银行|个人|官员', re.I)
ADDITIONAL_ALIASES = {
    'USA': ('U.S.', 'U.S.A.', 'US', 'American', 'Washington'),
    'CHN': ('Chinese', 'Beijing', 'PRC'), 'CAN': ('Canadian', 'Ottawa'),
    'AUS': ('Australian', 'Canberra'), 'JPN': ('Japanese', 'Tokyo'),
    'KOR': ('South Korean', 'Seoul'), 'PRK': ('North Korean', 'Pyongyang'),
    'MEX': ('Mexican', 'Mexico City'), 'RUS': ('Russian', 'Moscow'),
    'IRN': ('Iran', 'Iranian', 'Tehran', '伊朗'), 'GBR': ('United Kingdom', 'Britain', 'British', 'U.K.', 'UK', '英国'),
    'IND': ('India', 'Indian', 'New Delhi', '印度'), 'UKR': ('Ukraine', 'Ukrainian', 'Kyiv', '乌克兰'),
    'DEU': ('Germany', 'German', '德国'), 'FRA': ('France', 'French', '法国'),
    'BLR': ('Belarus', 'Belarusian', '白俄罗斯'), 'VEN': ('Venezuela', 'Venezuelan', '委内瑞拉'),
    'CUB': ('Cuba', 'Cuban', '古巴'), 'SYR': ('Syria', 'Syrian', '叙利亚'),
    'ISR': ('Israel', 'Israeli', '以色列'), 'TUR': ('Turkey', 'Türkiye', 'Turkish', '土耳其'),
    'BRA': ('Brazil', 'Brazilian', '巴西'), 'NLD': ('Netherlands', 'Dutch', '荷兰'),
    'CHE': ('Switzerland', 'Swiss', '瑞士'), 'ZAF': ('South Africa', 'South African', '南非'),
}
ALIASES = {name.casefold(): code for code, names in COUNTRIES.items() for name in names}
ALIASES.update({name.casefold(): code for code, names in ADDITIONAL_ALIASES.items() for name in names})
western = sorted((re.escape(name) for name in ALIASES if name.isascii()), key=len, reverse=True)
other = sorted((re.escape(name) for name in ALIASES if not name.isascii()), key=len, reverse=True)
COUNTRY = re.compile(r'(?<!\w)(?:' + '|'.join(western) + r')(?!\w)|' + '|'.join(other), re.I)


def spans(body):
    start = 0
    for boundary in CLAUSE_BREAK.finditer(body):
        end = boundary.start()
        if end > start:
            yield start, end
        start = boundary.end()
    if start < len(body):
        yield start, len(body)


def feature_text(record):
    body = record['text']
    parts = [record['title'], body[:2600]]
    for match in POLICY.finditer(body, 2600 if len(body) > 2600 else len(body)):
        parts.append(body[max(0, match.start() - 70):match.end() + 110])
        if len(parts) >= 18:
            break
    return '\n'.join(parts)


def mentions(text):
    return [m for m in COUNTRY.finditer(text) if m.group() not in {'us', 'uk'}]


def roles(text, trigger, policy):
    start = min(trigger.start(), policy.start())
    stop = max(trigger.end(), policy.end())
    countries = mentions(text)
    before = [m for m in countries if 0 <= start - m.end() <= 90]
    source = before[-1] if before else None
    after = [m for m in countries if 0 <= m.start() - stop <= 115]
    target = next((m for m in after if TARGET_CONTEXT.search(text[stop:m.start()])), None)
    passive = re.search(r'\bby\s+(?:the\s+)?$', text[stop:after[0].start()], re.I) if after else None
    if passive:
        source = after[0]
        target = before[-1] if before else None
    source_code = ALIASES[source.group().casefold()] if source else None
    target_code = ALIASES[target.group().casefold()] if target else None
    if source_code and source_code == target_code:
        target = None
        target_code = None
    entity_match = ENTITY.search(text, target.end(), min(len(text), target.end() + 33)) if target else None
    entity = text[target.start():entity_match.end()] if entity_match else None
    return (source.group() if source else None, source_code, target.group() if target else None,
            target_code, entity)


def date_from_text(text):
    m = DATE.search(text)
    if not m:
        return None, False
    try:
        found = date(*(int(x) for x in m.groups())).isoformat()
    except ValueError:
        return None, False
    return found, bool(re.search(r'effective|take[s]? effect|生效', text[max(0, m.start() - 35):m.start()], re.I))


def extract_actions(record):
    body = record['text']
    actions = []
    seen = set()
    for start, end in spans(body):
        sentence = body[start:end]
        first = POLICY.search(sentence)
        if not first:
            continue
        # Preserve original offsets while avoiding entire malformed HTML lines.
        left = max(0, first.start() - 200)
        right = min(len(sentence), first.end() + 350)
        raw = sentence[left:right]
        text = raw.strip()
        offset = start + left + len(raw) - len(raw.lstrip())
        policy = POLICY.search(text)
        if not policy:
            continue
        specific = [key for key, regex in TOOLS.items() if key != 'uncertain' and regex.search(text)]
        if not specific and NON_ECONOMIC.search(text):
            continue
        candidates = []
        for label, regex in ACTION_PATTERNS:
            for trigger in regex.finditer(text):
                distance = max(0, policy.start() - trigger.end(), trigger.start() - policy.end())
                if distance <= 82:
                    candidates.append((distance, trigger.start(), label, trigger))
        if not candidates:
            continue
        _, _, (action_type, status), trigger = min(candidates, key=lambda item: item[:2])
        source, source_code, target, target_code, entity = roles(text, trigger, policy)
        # A generic mention of sanctions needs an actor or a clearly named target.
        if not specific and not (source or target):
            continue
        policy_date, effective = date_from_text(text)
        publication = day(record.get('article_date'))
        historical = bool(HISTORY.search(text))
        if policy_date and publication and (publication - day(policy_date)).days > 90:
            historical = True
        if historical:
            action_type, status = 'historical_reference', 'historical'
        conditional = bool(CONDITIONAL.search(text))
        newness = 'no' if historical or status in {'removed', 'exempted', 'delayed'} else 'uncertain'
        if status in {'implemented', 'announced', 'expanded'} and not conditional and source and target:
            newness = 'yes'
        key = (source_code, target_code, tuple(specific), status, policy_date, conditional)
        if not source_code or not target_code:
            key += (text.casefold(),)
        if key in seen:
            continue
        seen.add(key)
        actions.append({
            'action_type': action_type, 'status': status, 'imposer': source,
            'imposer_country_iso3': source_code, 'target_entity': entity or target,
            'target_entity_type': 'entity_or_company' if entity else 'country' if target else 'unknown',
            'target_entity_country_iso3': target_code if entity else None,
            'target_country': target if not entity else None,
            'target_country_iso3': target_code if not entity else None,
            'measure_types': specific or ['uncertain'], 'industry_or_product': [],
            'is_new_or_upgrade': newness,
            'announced_date': policy_date if not effective else None,
            'effective_date': policy_date if effective else None, 'deadline_date': None,
            'date_precision': 'day' if policy_date else 'unknown', 'speaker': None,
            'attribution': 'unclear', 'conditional_or_negated': conditional,
            'response_to_action_ids': [], 'confidence': 'low',
            'evidence': [{'quote': text, 'start': offset, 'end': offset + len(text)}],
        })
    return actions


def label_document(record, score):
    actions = extract_actions(record)
    labels = {
        'historical': 'historical_only', 'preparation': 'threat_or_preparation',
        'relief': 'relief_or_reversal', 'new_or_upgrade': 'new_policy_action', 'context': 'uncertain',
    }
    if actions:
        article_labels = sorted({labels[phase(a)] for a in actions})
    elif score >= .55 or record['evidence_kind'] != 'full_text':
        article_labels = ['uncertain']
    else:
        article_labels = ['unrelated']
    flags = ['local_rules_and_classifier']
    if record['evidence_kind'] != 'full_text':
        flags.append('limited_source_' + record['evidence_kind'])
    annotation = {'annotation_status': 'complete', 'article_labels': article_labels,
                  'actions': actions, 'quality_flags': flags}
    validate_annotation(record, annotation)
    meta = article_meta(record)
    return {'doc_id': record['doc_id'], 'candidate_rank': record['candidate_rank'],
            'article_date': meta['publication_date'], 'available_date': meta['available_date'],
            'source_url': record['url'], 'model_time_split': meta['model_time_split'],
            'evidence_kind': record['evidence_kind'], 'evidence_source': record['evidence_source'],
            'annotation': annotation, 'local_relevance_score': round(float(score), 6),
            'provenance': {'label_type': 'local_classifier_and_rules', 'version': '1.0'}}


def action_records(record, annotated):
    meta = article_meta(record)
    for i, action in enumerate(annotated['annotation']['actions']):
        target = action['target_country_iso3'] or action['target_entity_country_iso3']
        yield {'action_id': uid('act', record['doc_id'], i), 'doc_id': record['doc_id'],
               'candidate_rank': record['candidate_rank'], 'source_url': record['url'],
               'article_title': record['title'], 'publication_date': meta['publication_date'],
               'available_date': meta['available_date'], 'temporal_eligible': meta['temporal_eligible'],
               'temporal_quality_flags': meta['temporal_quality_flags'],
               'source_country': action['imposer_country_iso3'], 'target_country_code': target,
               'target_scope': 'country' if action['target_country_iso3'] else 'entity_country' if target else 'unresolved',
               'phase': phase(action), 'action': action, 'event_id': None,
               'evidence_kind': record['evidence_kind'],
               'label_type': annotated['provenance']['label_type']}


def source_event_rows(source, inventory, action_index):
    by_url = {row['canonical_url']: row for row in inventory if row['canonical_url']}
    by_key = {row['url_key']: row for row in inventory if row['url_key']}
    labels = {'163': 'economic_restriction_candidate', '162': 'aid_reduction_candidate',
              '161': 'diplomatic_relations_candidate'}
    for event in read_jsonl(source / 'sanction_events.jsonl'):
        article = event.get('article') or {}
        entry = by_key.get(article.get('url_key')) or by_url.get(canonical_url(article.get('url') or '')) or {}
        doc_id = entry.get('doc_id')
        actions = action_index.get(doc_id, [])
        source_code = (event.get('actor1') or {}).get('iso3')
        target_code = (event.get('actor2') or {}).get('iso3')
        source_date = day(event.get('event_date'))
        compatible = []
        for a in actions:
            ann = a['action']
            action_date = day(ann.get('announced_date') or ann.get('effective_date'))
            if (source_code and target_code and (a['source_country'], a['target_country_code']) == (source_code, target_code)
                    and source_date and action_date and abs((source_date - action_date).days) <= 3
                    and not ann['conditional_or_negated']):
                compatible.append(a['action_id'])
        cameo = event.get('cameo') or {}
        if not doc_id:
            status = 'no_usable_article_evidence'
        elif entry['evidence_kind'] != 'full_text':
            status = 'limited_article_evidence'
        elif compatible:
            status = 'same_direction_and_near_date_candidate'
        elif actions:
            status = 'linked_article_has_actions'
        else:
            status = 'linked_article_no_action_extracted'
        yield {'upstream_event_id': event['event_id'], 'upstream_event_date': event['event_date'],
               'upstream_source_country': source_code, 'upstream_target_country': target_code,
               'cameo_code': cameo.get('code'), 'metadata_signal': labels.get(cameo.get('base_code'), 'other'),
               'source_url': article.get('url'), 'article_doc_id': doc_id,
               'evidence_kind': entry.get('evidence_kind', 'no_usable_evidence'),
               'alignment_status': status, 'linked_article_action_ids': [a['action_id'] for a in actions],
               'compatible_action_ids': compatible}


def run(source, work, out):
    released = list(read_jsonl(ROOT / '交付包/data/annotations_1800.jsonl'))
    seeds = {r['doc_id']: r for r in read_jsonl(ROOT / 'data/candidates_1800.jsonl')}
    candidates = list(read_jsonl(work / 'candidates_remaining.jsonl'))
    by_id = {r['doc_id']: r for r in candidates}
    flash_path = work / 'annotations_expansion.jsonl'
    completed = {r['doc_id']: r for r in read_jsonl(flash_path)
                 if r['doc_id'] in by_id and r['provenance'].get('auditor') == 'deepseek-flash'
                 and r['provenance'].get('extractor') == 'deepseek-flash'} if flash_path.exists() else {}
    training = released + list(completed.values())
    training_records = seeds | by_id
    print(json.dumps({'training_documents': len(training), 'reuse_flash': len(completed),
                      'program_documents': len(candidates) - len(completed)}), flush=True)
    classifier = relevance_model()
    classifier.fit([feature_text(training_records[r['doc_id']]) for r in training],
                   [bool(r['annotation']['actions']) for r in training])
    pending = [record for record in candidates if record['doc_id'] not in completed]
    scores = classifier.predict_proba([feature_text(record) for record in pending])[:, 1] if pending else []
    for index, (record, score) in enumerate(zip(pending, scores), 1):
        completed[record['doc_id']] = label_document(record, score)
        if index % 1000 == 0:
            print(json.dumps({'program_annotated': index, 'total': len(pending)}), flush=True)
    supplement = [completed[r['doc_id']] for r in candidates]
    assert len(supplement) == len(by_id) == len(candidates)
    assert not set(seeds) & set(by_id)
    out.mkdir(parents=True, exist_ok=True)
    original_actions = list(read_jsonl(ROOT / '交付包/data/policy_actions.jsonl'))
    new_actions = [action for record in candidates for action in action_records(record, completed[record['doc_id']])]
    action_index = defaultdict(list)
    for a in original_actions + new_actions:
        action_index[a['doc_id']].append(a)
    inventory = list(read_jsonl(work / 'source_article_inventory.jsonl'))
    annotated_by_id = {r['doc_id']: r for r in released + supplement}
    for row in inventory:
        doc = annotated_by_id.get(row['doc_id'])
        row['annotation_status'] = doc['annotation']['annotation_status'] if doc else 'insufficient_text'
        row['article_labels'] = doc['annotation']['article_labels'] if doc else ['uncertain']
        row['action_count'] = len(action_index.get(row['doc_id'], []))
    events = list(source_event_rows(source, inventory, action_index))
    assert len(events) == len({row['upstream_event_id'] for row in events})
    write_jsonl(out / 'annotations_supplement.jsonl', supplement)
    write_jsonl(out / 'policy_actions_supplement.jsonl', new_actions)
    write_jsonl(out / 'source_article_coverage.jsonl', inventory)
    write_jsonl(out / 'source_event_coverage.jsonl', events)
    summary = {
        'original_annotated_documents': len(released), 'reused_flash_documents': len(supplement) - len(pending),
        'local_program_documents': len(pending), 'total_text_evidence_documents': len(annotated_by_id),
        'supplement_documents_by_evidence_kind': Counter(r['evidence_kind'] for r in supplement),
        'supplement_actions': len(new_actions), 'supplement_actions_by_evidence_kind': Counter(a['evidence_kind'] for a in new_actions),
        'original_actions': len(original_actions), 'source_article_rows': len(inventory),
        'source_article_rows_without_usable_evidence': sum(not row['doc_id'] for row in inventory),
        'upstream_event_rows': len(events), 'event_alignment_statuses': Counter(r['alignment_status'] for r in events),
        'external_api_calls': 0,
    }
    (out / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--workdir', type=Path, default=WORK)
    parser.add_argument('--output', type=Path, default=WORK / '程序判别')
    args = parser.parse_args()
    run(args.source, args.workdir, args.output)
