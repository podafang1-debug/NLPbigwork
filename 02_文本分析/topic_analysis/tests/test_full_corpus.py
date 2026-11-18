import unittest
from collections import Counter
from research_completion.revised_release import active_data
from research_completion.full_corpus import SUPPLEMENT,topic_root
from topic_analysis.common import read_json,read_jsonl,digest


class FullCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=active_data()
        cls.articles=read_jsonl(cls.data/'articles.jsonl')
        cls.actions=read_jsonl(cls.data/'policy_actions.jsonl')

    def test_full_source_coverage_and_unique_annotations(self):
        annotations=read_jsonl(self.data/'annotations.jsonl')
        self.assertEqual(len(annotations),12243)
        self.assertEqual({r['doc_id'] for r in annotations},{r['doc_id'] for r in self.articles})
        self.assertEqual(len(read_jsonl(self.data/'source_article_coverage.jsonl')),24046)
        self.assertEqual(len(read_jsonl(self.data/'source_event_coverage.jsonl')),40022)
        self.assertEqual(len(self.actions),10849)

    def test_low_confidence_and_partial_text_not_promoted_to_graph_truth(self):
        extra={r['doc_id']:r for r in read_jsonl(SUPPLEMENT/'candidates_remaining.jsonl')}
        for a in self.actions:
            if a['doc_id'] not in extra:continue
            if a['action']['confidence']=='low' or extra[a['doc_id']]['evidence_kind']!='full_text':
                self.assertFalse(a['graph_eligible'])

    def test_topics_refit_on_full_eligible_text_not_legacy_sample(self):
        out=topic_root(self.data);manifest=read_json(out/'audit/input_manifest.json')
        self.assertEqual(manifest['counts']['input'],12243)
        self.assertGreater(manifest['counts']['selected'],11000)
        checked=read_json(out/'acceptance.json')['experiments_checked']
        self.assertEqual(len(checked),5)
        self.assertTrue(all(r['articles']==manifest['counts']['selected'] for r in checked.values()))
