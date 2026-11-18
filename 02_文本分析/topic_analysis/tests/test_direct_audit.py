import unittest
from pathlib import Path
from collections import Counter

from topic_analysis.common import ROOT,read_json,read_jsonl,digest
from research_completion.human_review import load_csv


class DirectAuditAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=ROOT/'02_文本分析/分析结果/研究框架补全/assistant_audit'
        cls.records=read_jsonl(cls.folder/'全部456项审核结果.jsonl')

    def test_every_frozen_task_has_a_nonhuman_review(self):
        self.assertEqual(len(self.records),456)
        self.assertEqual(len({r['uid'] for r in self.records}),456)
        self.assertEqual(Counter(r['group'] for r in self.records),{'upstream':20,'text':40,'forecast':96,'topic':300})
        self.assertTrue(all(r['reviewer_type']=='assistant' and not r['is_human_gold'] and not r['external_model_called'] for r in self.records))

    def test_all_authored_document_quotes_are_verbatim(self):
        packets={r['audit_doc_id']:r for r in read_json(self.folder/'reading_packets.json')}
        judgments=read_json(self.folder/'已阅读原文判断.json')
        self.assertEqual(len(judgments),93)
        self.assertEqual({r['doc'] for r in judgments},set(packets))
        for r in judgments:
            self.assertIn(r['quote'],packets[r['doc']]['text'])
            self.assertEqual(set(r.get('topics',{})),set(packets[r['doc']]['topic_proposals']))

    def test_uncertain_windows_never_become_negative_truth(self):
        windows=[r for r in self.records if r['group']=='forecast']
        self.assertEqual(Counter(r['conclusion'] for r in windows),{'reported_positive':44,'uncertain':52})
        self.assertTrue(all(not r['confirmed_negative'] and not r['eligible_for_human_gold_calibration'] for r in windows))
        self.assertEqual(next(r for r in windows if r['audit_window_id']=='W083')['conclusion'],'uncertain')
        self.assertEqual(next(r for r in windows if r['audit_window_id']=='W057')['conclusion'],'uncertain')

    def test_frozen_sources_and_human_tables_not_overwritten(self):
        hashes=read_json(ROOT/'02_文本分析/分析结果/上游接入核验/source_hashes.json')
        self.assertTrue(all(digest((ROOT/path).read_bytes())==sha for path,sha in hashes.items()))
        for name in ['文本任务人工填写.csv','预测窗口人工填写.csv']:
            rows=load_csv(ROOT/'02_文本分析/分析结果/研究框架补全/human_review'/name)
            self.assertTrue(all(not r['reviewer'] for r in rows))
