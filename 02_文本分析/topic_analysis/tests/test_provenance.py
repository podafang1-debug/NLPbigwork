import unittest
from pathlib import Path
from unittest.mock import patch

from topic_analysis.provenance import canonical_url, reconcile, split_overlap


class ProvenanceTests(unittest.TestCase):
    def test_tracking_alias_overlap_is_detected(self):
        rows = [{'doc_id': 'a', 'source_url': 'http://www.Example.com/news/?utm_source=x'},
                {'doc_id': 'b', 'source_url': 'https://example.com/news#section'}]
        overlaps = split_overlap(rows, {'a': 'train', 'b': 'test'})
        self.assertEqual(len(overlaps), 1)
        self.assertEqual(overlaps[0]['splits'], {'train': ['a'], 'test': ['b']})
        self.assertEqual(split_overlap(rows, {'a': 'train', 'b': 'train'}), [])

    def test_shared_upstream_key_detects_different_url_aliases(self):
        rows = [{'doc_id': 'a', 'source_url': 'https://example.com/old', 'source_url_keys': ['shared']},
                {'doc_id': 'b', 'source_url': 'https://example.com/new', 'source_url_keys': ['shared']}]
        self.assertEqual(split_overlap(rows, {'a': 'development', 'b': 'test'})[0]['identity'], 'key:shared')

    def test_language_and_quality_must_match_the_actual_body(self):
        article = {'doc_id': 'a', 'source_url': 'https://example.com/news', 'source_url_keys': ['k']}
        versions = [{'url': article['source_url'], 'url_key': 'k', 'text': 'other body', 'text_quality': 'full', 'lang': 'en'},
                    {'url': article['source_url'], 'url_key': 'k', 'text': 'actual body', 'text_quality': 'full', 'lang': 'es'}]

        def load(path):
            if path.name == 'articles.jsonl':
                return [article]
            if path.name == 'article_texts.jsonl':
                return [{'doc_id': 'a', 'text': 'actual body'}]
            return versions

        with patch('topic_analysis.provenance.read_jsonl', side_effect=load):
            result = reconcile(Path('release'))['a']
            self.assertEqual(result['upstream_language'], 'es')
            self.assertEqual(result['matched_source_lines'], [2])
            versions[1]['text_quality'] = 'paywall_partial'
            result = reconcile(Path('release'))['a']
            self.assertEqual(result['text_quality'], 'unverified')
            self.assertIsNone(result['upstream_language'])

    def test_conflicting_languages_are_not_silently_selected(self):
        article = {'doc_id': 'a', 'source_url': 'https://example.com/n'}
        versions = [{'url': article['source_url'], 'url_key': 'k', 'text': 'body', 'text_quality': 'full', 'lang': lang}
                    for lang in ['en', 'fr']]
        def load(path):
            if path.name == 'articles.jsonl':
                return [article]
            if path.name == 'article_texts.jsonl':
                return [{'doc_id': 'a', 'text': 'body'}]
            return versions
        with patch('topic_analysis.provenance.read_jsonl', side_effect=load):
            result = reconcile(Path('release'))['a']
            self.assertTrue(result['upstream_language_conflict'])
            self.assertIsNone(result['upstream_language'])
