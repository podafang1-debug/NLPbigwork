import unittest

from topic_analysis.interpretation import name_topics, audit_unknown, localized_dyads
from topic_analysis.review_view import diverse_documents


class InterpretationTests(unittest.TestCase):
    def test_dyad_topics_do_not_inherit_unrelated_article_units(self):
        actions=[{'action_id':'a','doc_id':'d','source_country':'USA','target_country_code':'CHN','graph_eligible':True,'event_id':'e'}]
        units=[{'doc_id':'d','topic':1,'action_ids':['a']},{'doc_id':'d','topic':2,'action_ids':[]}]
        rows=localized_dyads(units,actions,{'d':{}},minimum=1)
        result={r['topic']:r['articles'] for r in rows}
        self.assertEqual(result,{1:1,2:0})

    def test_duplicate_reports_and_representatives_are_not_resampled(self):
        articles = {'a':{'near_group':'g1'},'b':{'near_group':'g1'},
                    'c':{'near_group':'g2'},'d':{'near_group':'g3'}}
        self.assertEqual(diverse_documents(['a','b','c','d'],articles,5,excluded=['a']),['c','d'])

    def test_topic_labels_fail_when_frozen_structure_changes(self):
        with self.assertRaisesRegex(ValueError,'structure changed'):
            name_topics('semantic_bertopic',[{'topic':0}])

    def test_topic_overlay_preserves_algorithm_labels(self):
        topics=[{'topic':i,'label':f'raw{i}'} for i in range(6)]
        result=name_topics('semantic_segments',topics)
        self.assertEqual(topics[0]['label'],'raw0')
        self.assertEqual(result[0]['algorithm_label'],'raw0')
        self.assertEqual(result[0]['label_source'],'assistant_interpretation_not_human_gold')


if __name__=='__main__':
    unittest.main()
