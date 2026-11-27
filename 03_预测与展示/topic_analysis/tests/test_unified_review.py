import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research_completion.unified_review import workspace,import_bundle,check_record
from topic_analysis.common import write_json


class UnifiedReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=workspace()

    def test_all_tasks_are_present_and_not_marked_reviewed(self):
        records=self.data['records']
        self.assertEqual(len(records),456)
        self.assertEqual(len({r['uid'] for r in records}),456)
        self.assertTrue(all(not r['reviewed'] for r in records))
        used={r['doc'] for r in records if r['doc']}
        self.assertEqual(set(self.data['texts']),used)

    def test_empty_export_cannot_create_human_reviews(self):
        bundle={'schema_version':1,'task_set_hash':self.data['task_set_hash'],'reviewer_type':'human',
                'reviewer':'','review_mode':'assisted','scope':self.data['scope'],
                'records':[{'uid':r['uid'],'reviewed':False,'values':{}} for r in self.data['records']]}
        with tempfile.TemporaryDirectory() as temp,patch('research_completion.unified_review.workspace',return_value=self.data):
            path=Path(temp)/'review.json';write_json(path,bundle)
            result=import_bundle(path)
            self.assertEqual(result['reviewed_tasks'],0)
            self.assertFalse(result['applied'])
            bundle['reviewer_type']='assistant';write_json(path,bundle)
            with self.assertRaises(ValueError):import_bundle(path)

    def test_reviewed_task_requires_exact_evidence(self):
        task=next(t for t in self.data['records'] if t['group']=='upstream')
        values={f:'yes' for f in task['fields']};values['notes']='';values['evidence_quote']='fabricated source quote'
        submitted={'uid':task['uid'],'reviewed':True,'values':values}
        with self.assertRaises(ValueError):check_record(task,submitted,self.data,'Reviewer')
        values['evidence_quote']=self.data['texts'][task['doc']][:100]
        result=check_record(task,submitted,self.data,'Reviewer')
        self.assertEqual(result['human_reviewed'],'yes')
        self.assertIn('Reviewer',result['notes'])
        submitted['reviewed']='false'
        with self.assertRaises(ValueError):check_record(task,submitted,self.data,'Reviewer')

    def test_seen_suggestions_cannot_be_imported_as_blind_review(self):
        bundle={'schema_version':1,'task_set_hash':self.data['task_set_hash'],'reviewer_type':'human',
                'reviewer':'Reviewer','review_mode':'independent','suggestions_seen':True,
                'scope':self.data['scope'],'records':[]}
        with tempfile.TemporaryDirectory() as temp,patch('research_completion.unified_review.workspace',return_value=self.data):
            path=Path(temp)/'review.json';write_json(path,bundle)
            with self.assertRaisesRegex(ValueError,'assisted'):import_bundle(path)
