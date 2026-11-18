import csv
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from topic_analysis.common import ROOT,read_json,read_jsonl
from research_completion.revised_release import active_data
from research_completion.coursework import verify


class CourseworkTests(unittest.TestCase):
    def test_missing_current_pointer_never_falls_back_to_old_data(self):
        from research_completion.revised_release import active_predictions
        with tempfile.TemporaryDirectory() as temp, patch('research_completion.revised_release.HOME',Path(temp)):
            with self.assertRaises(FileNotFoundError):active_data()
            with self.assertRaises(FileNotFoundError):active_predictions()
    @classmethod
    def setUpClass(cls):
        cls.data=active_data();cls.directory=cls.data.parent
        cls.summary=read_json(cls.directory/'coursework/summary.json')

    def test_candidates_have_specific_dispositions(self):
        resolutions=read_json(self.directory/'coursework_dispositions.json')
        self.assertEqual({r['audit_doc_id'] for r in resolutions['candidate_dispositions']},{'D011','D018','D025'})
        self.assertEqual(len(resolutions['text_dispositions']),40)
        actions={a['action_id']:a for a in read_jsonl(self.data/'policy_actions.jsonl')}
        self.assertFalse(actions['act_fea270712a70027488ab']['analysis_eligible'])
        for r in resolutions['candidate_dispositions']:
            self.assertTrue(all(aid in actions for aid in r['action_ids']))
        for a in actions.values():
            if a.get('occurrence_kind')=='enforcement_of_existing_restriction':
                self.assertFalse(a['graph_eligible']);self.assertEqual(a['phase'],'historical')

    def test_unsupported_memberships_removed_from_reviewed_statistics(self):
        reviews=read_jsonl(ROOT/'02_文本分析/分析结果/研究框架补全/assistant_audit/topic_review.jsonl')
        for method in {r['method'] for r in reviews}:
            assignments={a['doc_id']:a for a in read_jsonl(self.directory/'topics'/method/'reviewed/article_topics.jsonl')}
            for review in reviews:
                if review['method']==method and review['doc_id'] in assignments:
                    self.assertEqual(assignments[review['doc_id']]['coursework_assessment'],'not_reviewed_for_current_fit')
            self.assertTrue((self.directory/'topics'/method/'reviewed/event_topics.csv').exists())

    def test_case_scope_and_review_denominators_are_explicit(self):
        self.assertEqual(self.summary['stance_case_count'],40)
        self.assertEqual(sum(self.summary['stance_cases'].values()),40)
        self.assertEqual(self.summary['sentiment_case_count'],40)
        self.assertLessEqual(self.summary['clean_statistic_articles'],self.summary['frozen_topic_articles'])
        self.assertEqual(self.summary['counts']['articles'],12243)
        for method in self.summary['reviewed_topic_methods']:
            self.assertEqual(sum(method[k] for k in ['supported','partial','unsupported','unassigned']),60)
            self.assertEqual(method['evaluation_scope'],'historical_1800_corpus_only_not_current_full_corpus_fit')

    def test_feature_increments_compare_nested_poisson_models(self):
        rows=self.summary['same_model_feature_increments']
        self.assertEqual(len(rows),18)
        for r in rows:
            self.assertTrue(r['baseline_method'].startswith('poisson_'))
            self.assertTrue(r['augmented_method'].startswith('poisson_'))
            self.assertAlmostEqual(r['mae_reduction'],r['baseline_mae']-r['augmented_mae'])
            self.assertEqual(r['improved'],r['augmented_mae']<r['baseline_mae'])

    def test_quotes_and_prediction_inputs_end_to_end(self):
        result=verify()
        self.assertTrue(result['passed']);self.assertEqual(result['external_model_calls'],0)
        self.assertTrue(result['data_only'])

    def test_core7_filter_excludes_background_countries(self):
        from downstream.server import Store
        store=Store();core={'CHN','USA','JPN','KOR','AUS','CAN','MEX'}
        graph=store.query('/v1/graph',{'core7':'true'})
        self.assertEqual({n['id'] for n in graph['nodes']},core)
        self.assertTrue(all(e['source'] in core and e['target'] in core and e['source']!=e['target'] for e in graph['edges']))
        self.assertLess(len(graph['edges']),len(store.events))
