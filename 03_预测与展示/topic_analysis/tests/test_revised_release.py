import csv
import copy
import unittest
from unittest.mock import patch

from topic_analysis.common import ROOT, digest, read_json, read_jsonl
from research_completion.revised_release import active_data, active_predictions, apply_action_patch, same_event, rebuild_events, rebuild_features
from downstream.server import Store


class RevisedReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = active_data()
        cls.manifest = read_json(cls.data.parent/'manifest.json')
        cls.actions = {a['action_id']: a for a in read_jsonl(cls.data/'policy_actions.jsonl')}
        cls.events = read_jsonl(cls.data/'policy_events.jsonl')

    def test_original_sources_preserved(self):
        base = ROOT/'02_文本分析/原始抽取/交付包/data'
        for name, expected in self.manifest['source_sha256'].items():
            self.assertEqual(digest((base/name).read_bytes()), expected)

    def test_reusing_verified_build_preserves_active_data(self):
        from research_completion.revised_release import build,HOME
        pointer=(HOME/'active.json').read_bytes()
        stamps={p.name:p.stat().st_mtime_ns for p in self.data.iterdir()}
        # A changed implementation may legitimately produce a staged version.
        # Repeated builds must agree and must never republish/truncate active data.
        built=build()
        self.assertEqual(build(),built)
        self.assertEqual((HOME/'active.json').read_bytes(),pointer)
        self.assertEqual({p.name:p.stat().st_mtime_ns for p in self.data.iterdir()},stamps)

    def test_store_predictions_stay_bound_to_loaded_release(self):
        store=Store()
        with patch('research_completion.revised_release.active_predictions',side_effect=AssertionError('global pointer must not be used')):
            self.assertTrue(store.query('/v1/predictions',{})['items'])

    def test_relief_and_tool_corrections_reach_events(self):
        relief = self.actions['act_8fbb5dfaba64a4922a20']
        self.assertEqual(relief['phase'], 'relief')
        self.assertEqual(relief['action']['status'], 'modified')
        linked = next(e for e in self.events if e['event_id'] == relief['event_id'])
        self.assertEqual(linked['phase'], 'relief')
        self.assertEqual(self.actions['act_cb0161002c24f929ff9b']['action']['measure_types'],
                         ['financial_or_asset_freeze'])

    def test_unqualified_actions_are_unlinked(self):
        for aid in ['act_ffd86035aa376c2c7796', 'act_cc1327690e24d1c926d4']:
            action = self.actions[aid]
            self.assertFalse(action['graph_eligible'])
            self.assertFalse(action['analysis_eligible'])
            self.assertIsNone(action['event_id'])
            self.assertFalse(any(aid in e['action_ids'] for e in self.events))

    def test_action_event_consistency_and_stable_identity(self):
        for event in self.events:
            self.assertEqual(event['event_id'], 'evt_'+digest([sorted(event['action_ids'])])[:20])
            for aid in event['action_ids']:
                action = self.actions[aid]
                self.assertEqual(action['event_id'], event['event_id'])
                self.assertEqual(action['phase'], event['phase'])
                self.assertEqual(action['action']['measure_types'], event['measure_types'])

    def test_unknown_is_never_a_negative_and_labels_have_availability(self):
        with (self.data/'dyad_week_features.csv').open(encoding='utf-8-sig') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), self.manifest['counts']['features'])
        for row in rows:
            self.assertGreaterEqual(row['label_available_date'], row['label_window_end'])
            if row['label_observation'] != 'positive':
                self.assertEqual(row['label_next30d'], '')
        evaluation = read_json(active_predictions()/'evaluation.json')
        self.assertEqual(evaluation['input_sha256'], digest((self.data/'dyad_week_features.csv').read_bytes()))
        for fold in evaluation['folds']:
            self.assertLess(fold['last_training_label_available'], fold['fit_cutoff'])
        self.assertTrue(all(r['risk_next30d'] is None for r in read_json(active_predictions()/'predictions.json')))

    def test_patch_does_not_mutate_source_and_api_reads_active_version(self):
        action = self.actions['act_cb0161002c24f929ff9b']
        original = action['phase']
        patched = apply_action_patch(action, {'set_phase':'context', 'reason':'synthetic mutation check'})
        self.assertEqual(action['phase'], original)
        self.assertEqual(patched['phase'], 'context')
        store = Store()
        self.assertEqual(store.query('/v1/health', {})['data_version'], self.data.parent.name)
        self.assertEqual(len(store.events), self.manifest['counts']['events'])

    def test_event_topic_exports_use_current_event_fields(self):
        events = {e['event_id']:e for e in self.events}
        methods = read_json(ROOT/'02_文本分析/分析结果/主题分析_全量/effective_config.json')['experiments']
        for method in methods:
            with (self.data.parent/'topics'/method/'event_topics.csv').open(encoding='utf-8-sig') as stream:
                rows = list(csv.DictReader(stream))
            self.assertTrue(rows)
            for row in rows:
                event = events[row['event_id']]
                self.assertEqual(row['phase'], event['phase'])
                self.assertEqual(row['dyad'], event['source']+'->'+event['target'])

    def test_distinct_provincial_policies_are_not_one_event(self):
        for event in self.events:
            members=[self.actions[aid] for aid in event['action_ids']]
            for i,left in enumerate(members):
                for right in members[i+1:]:
                    self.assertTrue(same_event(left,right),event['event_id'])
        liquor=[a for a in self.actions.values() if a['graph_eligible']
                and a['action']['target_entity']=='US liquor' and a['available_date']=='2025-12-08']
        self.assertGreaterEqual(len(liquor),5)
        self.assertGreaterEqual(len({a['event_id'] for a in liquor}),5)

    def test_new_action_is_linked_to_frozen_topic_spans(self):
        action=self.actions['act_a81e628dc8af6f489689']
        for method in ['semantic_document','semantic_segments','semantic_evidence']:
            for subfolder in [self.data.parent/'topics'/method,self.data.parent/'topics'/method/'reviewed']:
                with (subfolder/'event_topics.csv').open(encoding='utf-8-sig') as stream:
                    linked=[r for r in csv.DictReader(stream) if r['event_id']==action['event_id']]
                self.assertTrue(any(r['topic']!='' for r in linked),method)

    def test_reviewed_tariff_pause_is_one_event(self):
        ids=['act_47bfcc4cf816f324337d','act_63e7fcbc4fa67529c36c','act_c77d67046ceba2edba43']
        self.assertEqual(len({self.actions[i]['event_id'] for i in ids}),1)
        event=next(e for e in self.events if e['event_id']==self.actions[ids[0]]['event_id'])
        self.assertEqual(event['status'],'suspended')
        self.assertEqual(event['reported_statuses'],['delayed','suspended'])

    def test_unreviewed_new_actions_do_not_get_default_stance(self):
        attitudes={r['action_id']:r for r in read_jsonl(self.data.parent/'attitudes/action_attitudes.jsonl')}
        for aid in ['act_a81e628dc8af6f489689','act_9335f7a8d167fef770db','act_ea5f00b211da7185cee1']:
            self.assertFalse(attitudes[aid]['stance_reviewed'])
            self.assertNotEqual(attitudes[aid]['annotation_origin'],'current_assistant_direct_reading')
            if attitudes[aid]['annotation_origin']=='not_reviewed':
                self.assertEqual(attitudes[aid]['stance_toward_this_action']['label'],'uncertain')


class EventIdentityTests(unittest.TestCase):
    def action(self, actor='Canada', announced='2025-12-08', product='liquor'):
        return {'source_country':'CAN','target_country_code':'USA','target_scope':'country',
                'phase':'new_or_upgrade','government_level':'provincial',
                'action':{'imposer':actor,'announced_date':announced,'effective_date':None,
                          'industry_or_product':[product],'status':'announced',
                          'measure_types':['trade_restriction'],'target_entity':'US liquor'}}

    def test_policy_identity_uses_actor_date_and_product(self):
        left=self.action('Manitoba')
        self.assertTrue(same_event(left,copy.deepcopy(left)))
        self.assertFalse(same_event(left,self.action('Ontario')))
        self.assertFalse(same_event(left,self.action('Manitoba','2025-08-01')))
        self.assertFalse(same_event(left,self.action('Manitoba',product='steel')))
        self.assertTrue(same_event(self.action('Canada'),self.action('CAN')))

    def test_product_normalization_is_not_unrestricted_semantic_merging(self):
        self.assertTrue(same_event(self.action(product='Steel'),self.action(product='steel')))
        self.assertFalse(same_event(self.action(product='AI chips'),self.action(product='chip design software')))
        a=self.action(product='most imports');b=self.action(product='goods except petroleum')
        a['phase']=b['phase']='relief';a['action']['status']='delayed';b['action']['status']='suspended'
        self.assertFalse(same_event(a,b))
        a['reviewed_policy_identity']=b['reviewed_policy_identity']='reviewed-policy'
        self.assertTrue(same_event(a,b))
        b['action']['announced_date']='2025-12-09'
        self.assertFalse(same_event(a,b))

    def test_candidate_news_counts_do_not_depend_on_action_presence(self):
        articles=[{'doc_id':str(i),'upstream_directed_pairs':['USA->CAN','USA->CAN'],
                   'available_date':d,'temporal_eligible':True} for i,d in enumerate(['2020-01-01','2020-01-06','2020-01-07'])]
        articles.append({'doc_id':'bad-time','upstream_directed_pairs':['USA->CAN'],
                         'available_date':'2020-01-06','temporal_eligible':False})
        rows=rebuild_features([],[],articles)
        row=next(r for r in rows if r['imposer_country_iso3']=='USA' and r['target_country_iso3']=='CAN' and r['as_of_date']=='2020-01-06')
        self.assertEqual(row['candidate_article_count_7d'],2)
        self.assertEqual(row['action_article_count_7d'],0)

    def test_unknown_date_cannot_bridge_conflicting_policy_dates(self):
        # Reuse a real record shape so grouping, evidence and event output are exercised.
        seed=next(a for a in read_jsonl(active_data()/'policy_actions.jsonl') if a['graph_eligible'])
        records=[]
        for i,announced in enumerate([None,'2025-12-01','2025-12-02']):
            a=copy.deepcopy(seed);a.update(action_id=str(i),available_date='2025-12-08',temporal_eligible=True)
            a['action']['announced_date']=announced;records.append(a)
        texts={r['doc_id']:r for r in read_jsonl(active_data()/'article_texts.jsonl')}
        names={seed['source_country']:seed['source_country'],seed['target_country_code']:seed['target_country_code']}
        events=rebuild_events(records,texts,names)
        self.assertEqual(len(events),2)
        self.assertFalse(any({'1','2'}<=set(e['action_ids']) for e in events))
