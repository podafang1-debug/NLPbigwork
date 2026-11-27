import unittest
from downstream.server import Store
from topic_analysis.common import ROOT,read_json


class DownstreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.store=Store()

    def test_api_filters_pagination_and_unknown_ids(self):
        response=self.store.query('/v1/events',{'source':'USA','limit':'7'})
        self.assertLessEqual(len(response['items']),7)
        self.assertTrue(all(e['source']=='USA' for e in response['items']))
        self.assertIn('next_cursor',response)
        second=self.store.query('/v1/events',{'source':'USA','limit':'7','cursor':response['next_cursor']})
        self.assertFalse(set(e['event_id'] for e in second['items']) & set(e['event_id'] for e in response['items']))
        with self.assertRaises(ValueError):self.store.query('/v1/events',{'limit':'100000'})
        with self.assertRaises(KeyError):self.store.query('/v1/articles/not-an-id',{})

    def test_graph_only_contains_connected_nodes(self):
        g=self.store.query('/v1/graph',{'phase':'relief'})
        ids={n['id'] for n in g['nodes']}
        self.assertTrue(all(e['phase']=='relief' and e['source'] in ids and e['target'] in ids for e in g['edges']))
        self.assertEqual(g['risk_predictions'],[])
        self.assertIn('coverage',g)

    def test_frontend_utf16_evidence_matches_original(self):
        for event in self.store.events.values():
            for ev in event['evidence']:
                raw=self.store.texts[ev['doc_id']]['text'].encode('utf-16-le')
                for q in ev['quotes']:
                    self.assertEqual(raw[q['start_utf16']*2:q['end_utf16']*2].decode('utf-16-le'),q['quote'])

    def test_forecast_windows_and_no_fabricated_risk(self):
        from research_completion.revised_release import active_predictions
        folder=active_predictions()
        if not (folder/'evaluation.json').exists():self.skipTest('Run forecast experiment first')
        evaluation=read_json(folder/'evaluation.json')
        for fold in evaluation['folds']:
            self.assertLess(fold['last_training_label_window'],fold['fit_cutoff'])
        self.assertTrue(all(r['risk_next30d'] is None for r in read_json(folder/'predictions.json')))
        self.assertEqual(evaluation['true_negatives_created'],0)
