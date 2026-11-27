import copy
import unittest

from topic_analysis.analysis import refresh_action_links


class ActionLinkTests(unittest.TestCase):
    def test_links_follow_current_evidence_and_exclude_removed_actions(self):
        units=[{'doc_id':'doc','start':10,'end':20,'text':'unchanged',
                'action_ids':['obsolete'],'overlaps_evidence':True}]
        original=copy.deepcopy(units)
        actions=[{'doc_id':'doc','action_id':'new','action':{'evidence':[{'start':15,'end':25}]}},
                 {'doc_id':'doc','action_id':'removed','analysis_eligible':False,
                  'action':{'evidence':[{'start':11,'end':19}]}},
                 {'doc_id':'doc','action_id':'touching_boundary','action':{'evidence':[{'start':20,'end':30}]}},
                 {'doc_id':'other','action_id':'other_doc','action':{'evidence':[{'start':11,'end':19}]}}]
        linked=refresh_action_links(units,actions)
        self.assertEqual(linked[0]['action_ids'],['new'])
        self.assertEqual(linked[0]['text'],'unchanged')
        self.assertEqual(units,original)
        self.assertEqual(refresh_action_links(units,[])[0]['action_ids'],[])
        self.assertFalse(refresh_action_links(units,[])[0]['overlaps_evidence'])
