import tempfile
import unittest
from pathlib import Path

import numpy as np

from downstream.integration import SemanticFeatures, processing_summary
from downstream.server import Store
from research_completion.revised_release import active_data, text_fingerprint
from topic_analysis.common import read_jsonl


class HandoffTests(unittest.TestCase):
    def test_newline_only_changes_do_not_change_implementation_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            a,b=Path(directory)/'a.py',Path(directory)/'b.py'
            a.write_bytes(b'a=1\nb=2\n');b.write_bytes(b'a=1\r\nb=2\r\n')
            self.assertEqual(text_fingerprint(a),text_fingerprint(b))
            b.write_bytes(b'a=2\nb=2\n')
            self.assertNotEqual(text_fingerprint(a),text_fingerprint(b))

    def test_predictions_filter_country_pair_and_share_count_date(self):
        store=Store()
        counts=store.query('/v1/count-predictions',{'source':'USA','target':'CHN','phase':'relief'})
        self.assertTrue(counts['items'])
        self.assertTrue(all((r['source'],r['target'],r['phase'])==('USA','CHN','relief') for r in counts['items']))
        ranking=store.query('/v1/predictions',{'source':'USA','target':'CHN','as_of_date':counts['as_of_date']})
        self.assertEqual(len(ranking['items']),1)
        r=ranking['items'][0]
        self.assertEqual((r['imposer_country_iso3'],r['target_country_iso3'],r['as_of_date']),('USA','CHN',counts['as_of_date']))
        self.assertFalse(store.query('/v1/count-predictions',{'as_of_date':'2099-01-01'})['items'])
        with self.assertRaises(ValueError):store.query('/v1/count-predictions',{'method':'nonexistent'})

    def test_lineage_covers_articles_and_preserves_action_links(self):
        data=active_data();lineage=read_jsonl(data/'lineage.jsonl')
        articles=read_jsonl(data/'articles.jsonl');actions=read_jsonl(data/'policy_actions.jsonl')
        self.assertEqual({a['doc_id'] for a in articles},{r['doc_id'] for r in lineage})
        recorded={a['action_id']:a['event_id'] for r in lineage for a in r['actions']}
        self.assertEqual(recorded,{a['action_id']:a['event_id'] for a in actions})
        summary=processing_summary(data)
        self.assertEqual(summary['original_articles']+summary['supplement_articles'],len(articles))

    def test_future_vectors_cannot_change_fit_or_past_features(self):
        obj=SemanticFeatures.__new__(SemanticFeatures)
        obj.articles=[{'doc_id':str(i),'available_date':f'2022-01-{i+1:02d}',
                       'upstream_directed_pairs':['USA->CHN']} for i in range(10)]
        obj.articles.append({'doc_id':'future','available_date':'2024-01-01','upstream_directed_pairs':['USA->CHN']})
        obj.vectors=np.random.default_rng(7).normal(size=(11,16));obj.source={}
        rows=[{'imposer_country_iso3':'USA','target_country_iso3':'CHN','as_of_date':'2022-01-11'}]
        fields,first,audit=obj.transform_fold(rows,'2023-01-01')
        obj.vectors[-1,:]=10000
        _,second,other=obj.transform_fold(rows,'2023-01-01')
        np.testing.assert_allclose([first[0][f] for f in fields],[second[0][f] for f in fields])
        self.assertEqual(audit,other)
        self.assertLess(audit['last_fit_document_date'],audit['fit_cutoff'])
