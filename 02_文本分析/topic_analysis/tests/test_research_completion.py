import copy
import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from research_completion.attitudes import prototype_scores,strength,stance_guard
from downstream.count_forecast import between,block_interval
from research_completion.human_review import validated_panel,preserve,calibrated
from topic_analysis.common import ROOT,read_json,read_jsonl


class ResearchCompletionTests(unittest.TestCase):
    def fixture(self):
        row={'task_id':'task','source':'USA','target':'CHN','as_of_date':'2023-01-01','window_end':'2023-01-31',
             'split':'validation','reviewer':'Independent reviewer','reviewer_type':'human','event_label':'1',
             'coverage_complete':'yes','source_scope_id':'test-fixture-only','source_urls':'https://usa.example.invalid/policy',
             'event_date':'2023-01-15','evidence_quote':'Synthetic policy evidence.','coverage_notes':'Synthetic complete scope.'}
        frozen={'task':{**row,'selection_probability':.2}}
        scope={'source_scope_id':'test-fixture-only','confirmed_by_human':'Synthetic fixture','complete':True,
               'window_search_protocol':'Synthetic test only',
               'official_channels_by_source':{c:['https://'+c.lower()+'.example.invalid'] for c in ['AUS','CAN','CHN','JPN','KOR','MEX','USA']}}
        return row,frozen,scope

    def test_ambiguous_embeddings_abstain_and_no_probability(self):
        scores=prototype_scores(np.array([[1.,0.],[0.,1.]]),np.array([[1.,0.],[.99,.1]]),['a','b'])
        self.assertEqual(scores[0]['label'],'uncertain')
        self.assertEqual(scores[1]['label'],'b')
        self.assertFalse(scores[0]['is_probability'])

    def test_conditional_strength_is_not_upgraded(self):
        self.assertIsNone(strength({'conditional_or_negated':True,'measure_types':['tariff']},'comprehensive sanctions')['level_proposal'])
        self.assertIsNone(strength({'measure_types':['unspecified']},'sanctions')['level_proposal'])

    def test_imposing_a_policy_is_not_supporting_it(self):
        score={'label':'support','proposal':'support','margin':.2}
        guarded=stance_guard(score,'The government imposed export controls on chips.','media_narration')
        self.assertEqual(guarded['label'],'uncertain')
        self.assertEqual(stance_guard(score,'The minister welcomed the sanctions.','direct_quote')['label'],'support')
        mixed='The minister welcomed the sanctions but the opposition condemned the sanctions.'
        self.assertEqual(stance_guard(score,mixed,'direct_quote')['label'],'uncertain')

    def test_forecast_window_open_left_closed_right(self):
        events=[{'first_available_date':d} for d in ['2023-01-01','2023-01-31','2023-02-01']]
        self.assertEqual(between(events,'2023-01-01','2023-01-31'),1)
        self.assertEqual(block_interval([1.]*10),[1.,1.])

    def test_incomplete_or_assistant_labels_cannot_calibrate(self):
        row,frozen,scope=self.fixture()
        self.assertEqual(validated_panel([row],frozen,scope)[0]['weight'],5.)
        for field,value in [('reviewer_type','assistant'),('coverage_complete','no'),('event_date','2023-02-01'),
                            ('source_urls','https://usa.example.invalid.evil.org/policy')]:
            bad={**row,field:value}
            with self.assertRaises(ValueError):validated_panel([bad],frozen,scope)
        with self.assertRaises(ValueError):validated_panel([row],frozen,{**scope,'complete':False})
        self.assertEqual(validated_panel([{**row,'event_label':'uncertain'}],frozen,scope),[])

    def test_negative_requires_coverage_and_window_identity_is_frozen(self):
        row,frozen,scope=self.fixture()
        negative={**row,'event_label':'0','coverage_notes':''}
        with self.assertRaises(ValueError):validated_panel([negative],frozen,scope)
        with self.assertRaises(ValueError):validated_panel([{**row,'as_of_date':'2023-01-02'}],frozen,scope)

    def test_review_exports_preserve_human_work(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'review.csv'
            preserve(path,[{'task_id':'a','doc_id':'d','reviewer':'Actual person'}],'task_id')
            preserve(path,[{'task_id':'a','doc_id':'d','reviewer':''}],'task_id')
            with path.open(encoding='utf-8-sig') as f:self.assertEqual(next(csv.DictReader(f))['reviewer'],'Actual person')
            with self.assertRaises(ValueError):preserve(path,[{'task_id':'a','doc_id':'different','reviewer':''}],'task_id')

    def test_calibration_pipeline_runs_only_on_synthetic_test_fixture(self):
        row,_,scope=self.fixture();reviews=[];frozen=[];features=[]
        for split,year in [('train',2020),('validation',2022),('historical_test',2024)]:
            for i in range(24):
                tid=split+str(i);day=f'{year}-01-{i+1:02d}';end=f'{year}-03-01'
                r={**row,'task_id':tid,'as_of_date':day,'window_end':end,'event_date':f'{year}-02-01',
                   'split':split,'event_label':str(i%2)}
                reviews.append(r);frozen.append({**r,'selection_probability':.25})
                features.append({'imposer_country_iso3':'USA','target_country_iso3':'CHN','as_of_date':day,
                                 'article_count_7d':str(i%2),'preparation_mentions_7d':str(i%3)})
        def load(path):return features if path.name=='dyad_week_features.csv' else reviews
        with tempfile.TemporaryDirectory() as temp, patch('research_completion.human_review.OUT',Path(temp)), \
             patch('research_completion.human_review.load_csv',side_effect=load), \
             patch('research_completion.human_review.read_json',return_value=scope), \
             patch('research_completion.human_review.read_jsonl',return_value=frozen):
            result=calibrated()
            self.assertEqual(len(result),24)
            self.assertTrue(all(0<=r['probability_in_reviewed_source_scope']<=1 for r in result))

    def test_full_artifacts_counts_and_temporal_separation(self):
        folder=ROOT/'02_文本分析/分析结果/研究框架补全'
        if not (folder/'attitudes/manifest.json').exists():self.skipTest('Run local attitudes first')
        m=read_json(folder/'attitudes/manifest.json')
        self.assertEqual(m['articles'],1800);self.assertEqual(m['actions'],2858)
        self.assertEqual(len(read_jsonl(folder/'attitudes/action_attitudes.jsonl')),2858)
        forecast=read_json(folder/'count_forecast/evaluation.json')
        self.assertEqual(len(forecast['metrics']),45)
        self.assertTrue(all(r['train_label_end_max']<r['test_start'] for r in forecast['metrics']))
        self.assertFalse(forecast['event_risk_available'])
