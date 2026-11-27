import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from topic_analysis.common import write_json,write_jsonl
from topic_analysis.final_report import expanded_audit


class FinalReportAuditTests(unittest.TestCase):
    def fixture(self, root, split='development', text='The policy is only proposed.'):
        write_json(root/'interpretation/expanded_audit_selection.json',{'selected':[{'doc_id':'fixture','year':'2024','chars':len(text),'source':'example.test'}]})
        write_jsonl(root/'prepared/articles.jsonl',[{'doc_id':'fixture','title':'Example','text':text}])
        write_jsonl(root/'audit/review_split.jsonl',[{'doc_id':'fixture','split':split}])
        write_jsonl(root/'experiments/semantic_bertopic/article_topics.jsonl',[{'doc_id':'fixture','topics':[]}])

    def test_expanded_audit_rejects_test_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.fixture(root,split='test')
            with patch('topic_analysis.final_report.REVIEWS',[('proposal','only proposed','Not implemented')]):
                with self.assertRaisesRegex(ValueError,'development-only'):
                    expanded_audit(root)

    def test_audit_quote_offsets_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.fixture(root)
            with patch('topic_analysis.final_report.REVIEWS',[('proposal','only proposed','Not implemented')]):
                result=expanded_audit(root)[0]
            self.assertEqual('The policy is only proposed.'[result['start']:result['end']],result['quote'])
            self.assertFalse(result['is_human_gold'])
            self.assertFalse(result['assignment_changed'])
