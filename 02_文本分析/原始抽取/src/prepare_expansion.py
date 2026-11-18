"""Inventory every source row and queue all locally available evidence."""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from prepare_corpus import (
    GENERIC_TITLE, canonical_url, merge_metadata, normalized_body,
    read_jsonl, score_and_flag, sha256, source_event_map, split_year, write_jsonl,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent.parent / '01_数据准备/上游语料/数据'
WORK = ROOT.parent / '全量补标'
NON_ARTICLE = re.compile(
    r'(?i)^(?:403|404|503|access denied|forbidden|just a moment|error|page not found|'
    r'captcha|subscribe|sign in|login|robot check|service unavailable|attention required|'
    r'not acceptable|unavailable|新闻首页|访问受限|页面不存在)\b'
)


def credible_title(title):
    return len(title.strip()) >= 12 and not GENERIC_TITLE.fullmatch(title.strip()) and not NON_ARTICLE.match(title.strip())


def usable_fragment(text):
    stripped = text.strip()
    return (len(stripped) >= 45 and len(re.findall(r'[\w\u4e00-\u9fff]', stripped)) >= 30
            and not NON_ARTICLE.match(stripped[:100]))


def build(source, out):
    out.mkdir(parents=True, exist_ok=True)
    original = list(read_jsonl(source / 'sanction_articles.jsonl'))
    event_path = source / 'sanction_event_article.jsonl'
    events_by_key, events_by_url = source_event_map(event_path)
    seeds = {doc['doc_id']: doc for doc in read_jsonl(ROOT / 'data/candidates_1800.jsonl')}
    existing = {row['doc_id'] for row in read_jsonl(ROOT / '交付包/data/annotations_1800.jsonl')}
    if existing != set(seeds):
        raise ValueError('The delivered annotations and original candidate IDs do not agree')
    full = list(read_jsonl(ROOT / 'data/articles_index.jsonl'))
    missing = existing - {row['doc_id'] for row in full}
    if missing:
        raise ValueError(f'{len(missing)} delivered documents are missing from the original source files')

    candidates = {}
    by_url = {}
    by_key = {}
    by_text = {}
    for doc in full:
        previous = seeds.get(doc['doc_id'])
        if previous and previous['text'] != doc['text']:
            raise ValueError(f"Source text changed for delivered document {doc['doc_id']}")
        doc['evidence_kind'] = 'full_text'
        doc['evidence_source'] = 'source_article_text'
        candidates[doc['doc_id']] = doc
        by_text[doc['text_sha256']] = doc['doc_id']
        by_url.update((url, doc['doc_id']) for url in doc['url_aliases'] if url)
        by_key.update((key, doc['doc_id']) for key in doc.get('source_url_keys', []) if key)

    # The event export contains its own copy of article evidence. Reuse it if
    # the article table or its on-disk text copy is incomplete.
    event_source_count = 0
    event_article = {}
    for event in read_jsonl(event_path):
        event_source_count += 1
        article = event.get('article') or {}
        url = canonical_url(article.get('url') or '')
        if not url or url in by_url:
            continue
        previous = event_article.get(url, {})
        score = (article.get('text_quality') == 'full', len(article.get('text') or ''), bool(article.get('title')))
        old_score = (previous.get('text_quality') == 'full', len(previous.get('text') or ''), bool(previous.get('title')))
        if score > old_score:
            event_article[url] = article

    groups = defaultdict(list)
    for index, row in enumerate(original, 1):
        url = canonical_url(row.get('url') or '')
        groups[url or f'missing-url:{index}'].append((index, row))

    inventory = []
    for url, group in groups.items():
        source_rows = [row for _, row in group]
        keys = {row.get('url_key') for row in source_rows if row.get('url_key')}
        doc_id = by_url.get(url) or next((by_key[key] for key in sorted(keys) if key in by_key), None)
        if doc_id is None:
            options = [('source_article_text', row) for row in source_rows]
            if url in event_article:
                options.append(('linked_event_article_copy', event_article[url]))
            for row in source_rows:
                key = str(row.get('url_key') or '')
                if (row.get('text') or '').strip() or not re.fullmatch(r'[a-fA-F0-9]{40}', key):
                    continue
                path = source / 'article_text' / f'{key}.txt'
                if path.is_file():
                    text = path.read_text(encoding='utf-8-sig', errors='replace').strip()
                    if usable_fragment(text):
                        options.append(('local_text_copy', dict(row, text=text, text_quality='recovered_fragment')))
            allowed = {'full', 'too_short', 'paywall_partial', 'recovered_fragment'}
            fragments = [(origin, row) for origin, row in options if row.get('text_quality') in allowed and usable_fragment(row.get('text') or '')]
            if fragments:
                origin, best = max(fragments, key=lambda item: (item[1].get('text_quality') == 'full', len(item[1]['text'])))
                kind = 'full_text' if best.get('text_quality') == 'full' else 'text_fragment'
            else:
                titles = [(origin, row) for origin, row in options if credible_title(row.get('title') or '') and row.get('text_quality') not in {'nav_like', 'error_page'}]
                if titles:
                    origin, selected = max(titles, key=lambda item: len(item[1]['title']))
                    best = dict(selected, text=selected['title'], text_quality='title_only')
                    kind = 'title_only'
                else:
                    best = None
            if best is not None:
                digest = sha256(normalized_body(best['text']))
                # A matching body can reuse evidence and annotation. A headline
                # alone is never deduplicated across different source URLs.
                doc_id = by_text.get(digest) if kind != 'title_only' else None
                if doc_id is None:
                    metadata_rows = [best, *(dict(row, text='', text_quality='metadata') for row in source_rows)]
                    doc = merge_metadata(metadata_rows, events_by_key, events_by_url, allow_partial=True)
                    if not doc:
                        raise ValueError(f'Unable to retain available evidence for {url}')
                    if url.startswith('missing-url:') and kind == 'title_only':
                        doc['doc_id'] = sha256(url)
                    doc_id = doc['doc_id']
                    doc['evidence_kind'] = kind
                    doc['evidence_source'] = origin
                    doc['exact_duplicate_count'] = 0
                    score_and_flag(doc)
                    candidates[doc_id] = doc
                    if kind != 'title_only':
                        by_text[digest] = doc_id
                if not url.startswith('missing-url:'):
                    by_url[url] = doc_id
                by_key.update((key, doc_id) for key in keys)
        if doc_id is not None:
            doc = candidates[doc_id]
            doc['source_url_keys'] = sorted(set(doc.get('source_url_keys', ())) | keys)
        for index, row in group:
            doc = candidates.get(doc_id)
            inventory.append({
                'source_row': index, 'url': row.get('url'), 'canonical_url': canonical_url(row.get('url') or ''),
                'url_key': row.get('url_key'), 'title': row.get('title'), 'source_text_quality': row.get('text_quality'),
                'fetch_status': row.get('fetch_status'), 'source_event_ids': row.get('event_ids') or [],
                'doc_id': doc_id, 'evidence_kind': doc['evidence_kind'] if doc else 'no_usable_evidence',
                'evidence_source': doc.get('evidence_source') if doc else None,
                'previously_annotated': doc_id in existing,
            })

    # Keep the old ranks. New ranks are deterministic so checkpoints resume
    # across process restarts. The queue covers every available evidence tier.
    tier = {'full_text': 0, 'text_fragment': 1, 'title_only': 2}
    supplement = sorted((doc for doc in candidates.values() if doc['doc_id'] not in existing),
                        key=lambda doc: (tier[doc['evidence_kind']], -doc['keyword_hits'], doc['doc_id']))
    for rank, doc in enumerate(supplement, len(existing) + 1):
        doc['candidate_rank'] = rank
        doc['model_time_split'] = split_year(doc['article_year'])
    write_jsonl(out / 'candidates_remaining.jsonl', supplement)
    write_jsonl(out / 'source_article_inventory.jsonl', sorted(inventory, key=lambda row: row['source_row']))
    summary = {
        'source_article_rows': len(original), 'upstream_event_rows': event_source_count,
        'previously_annotated_documents': len(existing), 'queued_documents': len(supplement),
        'queued_by_evidence_kind': Counter(doc['evidence_kind'] for doc in supplement),
        'queued_by_evidence_source': Counter(doc['evidence_source'] for doc in supplement),
        'source_article_rows_by_evidence_kind': Counter(row['evidence_kind'] for row in inventory),
        'queued_characters': sum(len(doc['text']) for doc in supplement),
    }
    (out / 'inventory_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--out', type=Path, default=WORK)
    args = parser.parse_args()
    build(args.source, args.out)
