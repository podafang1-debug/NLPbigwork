from copy import deepcopy
from pathlib import Path
import unittest

from topic_analysis.common import read_json
from topic_analysis.verification import evaluate


class OfficialVerificationTests(unittest.TestCase):
    def setUp(self):
        self.cases=read_json(Path(__file__).resolve().parents[1]/'official_verification.json')['cases']

    def test_later_rule_not_available_at_prior_news_date(self):
        result=evaluate(self.cases[2])
        self.assertTrue(result['later_than_news'])
        self.assertFalse(result['usable_as_news_date_official_evidence'])
        self.assertFalse(result['core_event_supported'])

    def test_later_source_cannot_be_promoted_to_asof_confirmation(self):
        record=deepcopy(self.cases[2]);record['status']='core_event_supported'
        with self.assertRaisesRegex(ValueError,'Later source'):
            evaluate(record)

    def test_same_day_requires_intraday_check(self):
        result=evaluate(self.cases[1])
        self.assertTrue(result['same_day_requires_intraday_check'])
        self.assertFalse(result['usable_as_news_date_official_evidence'])

    def test_lookalike_official_host_rejected(self):
        record=deepcopy(self.cases[0]);record['source_url']='https://www.whitehouse.gov.example.test/page'
        with self.assertRaisesRegex(ValueError,'official HTTPS'):
            evaluate(record)

    def test_announced_rule_not_yet_in_force(self):
        record=deepcopy(self.cases[0]);record['news_available_date']='2026-09-10'
        with self.assertRaisesRegex(ValueError,'future effective date'):
            evaluate(record)
