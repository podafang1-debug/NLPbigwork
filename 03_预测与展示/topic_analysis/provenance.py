"""Reconcile frozen NLP inputs against upstream bodies without modifying either release."""
from __future__ import annotations

import importlib.util
from functools import lru_cache
from collections import defaultdict
from pathlib import Path

from .common import ROOT, digest, read_jsonl


@lru_cache(maxsize=1)
def _url_normalizer():
    # Reuse the upstream candidate builder's exact URL contract.
    spec = importlib.util.spec_from_file_location("candidate_urls", ROOT / "02_文本分析/原始抽取/src/prepare_corpus.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.canonical_url


def canonical_url(value):
    return _url_normalizer()(value)


def url_keys(row):
    keys = {"key:" + x for x in row.get("source_url_keys", []) if x}
    urls = [row.get("source_url"), row.get("canonical_url")] + row.get("url_aliases", [])
    keys.update("url:" + canonical_url(x) for x in urls if x)
    return keys


def reconcile(release):
    articles = read_jsonl(Path(release) / "data/articles.jsonl")
    texts = {r['doc_id']: r['text'] for r in read_jsonl(Path(release) / "data/article_texts.jsonl")}
    index = defaultdict(list)
    source = ROOT / "01_数据准备/上游语料/数据/sanction_articles.jsonl"
    for n, row in enumerate(read_jsonl(source), 1):
        meta = {k: row.get(k) for k in ('url', 'url_key', 'text_quality', 'lang', 'lang_method', 'lang_confidence')}
        meta.update(source_line=n, body_hash=digest((row.get('text') or '').encode()))
        for key in {'key:' + (row.get('url_key') or ''), 'url:' + canonical_url(row.get('url'))}:
            index[key].append(meta)
    result = {}
    for article in articles:
        matches = {r['source_line']: r for key in url_keys(article) for r in index.get(key, [])}
        body_hash = digest(texts[article['doc_id']].encode())
        exact = [r for r in matches.values() if r['body_hash'] == body_hash]
        full = [r for r in exact if r['text_quality'] == 'full']
        languages = sorted({r['lang'] for r in full if r['lang'] and r['lang'] != 'unknown'})
        result[article['doc_id']] = {
            'doc_id': article['doc_id'], 'body_hash': body_hash,
            'matched_source_lines': sorted(r['source_line'] for r in full),
            'url_match_count': len(matches), 'exact_body_matches': len(exact),
            'text_quality': 'full' if full else 'unverified',
            'upstream_language': languages[0] if len(languages) == 1 else None,
            'upstream_language_conflict': len(languages) > 1,
            'upstream_languages': languages,
            'url_identity_keys': sorted(url_keys(article) | {
                key for r in matches.values() for key in
                ('key:' + (r['url_key'] or ''), 'url:' + canonical_url(r['url']))}),
        }
    return result


def split_overlap(rows, split_by_doc):
    owners = defaultdict(lambda: defaultdict(set))
    for row in rows:
        if row['doc_id'] not in split_by_doc:
            continue
        for key in row.get('url_identity_keys', sorted(url_keys(row))):
            owners[key][split_by_doc[row['doc_id']]].add(row['doc_id'])
    return [{'identity': key, 'splits': {s: sorted(ids) for s, ids in groups.items()}}
            for key, groups in sorted(owners.items()) if len(groups) > 1]
