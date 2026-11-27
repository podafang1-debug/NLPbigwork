import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from research_completion.revised_release import publish_release,using_release,active_data,active_predictions
from research_completion.coursework import rebuild
from topic_analysis.common import write_json,read_json


class PublicationTests(unittest.TestCase):
    def test_failed_forecast_does_not_publish(self):
        for failure in ['ranking','counts','final','verify']:
            calls=[]
            def step(name):
                def call(*args,**kwargs):
                    calls.append(name)
                    if name==failure:raise RuntimeError('injected '+name+' failure')
                return call
            with patch('research_completion.revised_release.build',return_value=Path('staged/data')), \
                 patch('research_completion.revised_release.using_release',return_value=nullcontext()), \
                 patch('research_completion.revised_release.publish_release') as publish, \
                 patch('research_completion.full_corpus.prepare_topics',return_value=__import__('research_completion.full_corpus',fromlist=['LEGACY_TOPICS']).LEGACY_TOPICS), \
                 patch('downstream.forecast.run',side_effect=step('ranking')), \
                 patch('downstream.count_forecast.run',side_effect=step('counts')), \
                 patch('research_completion.final_checks.run',side_effect=step('final')), \
                 patch('research_completion.coursework.verify',side_effect=step('verify')):
                with self.assertRaises(RuntimeError):rebuild()
                publish.assert_not_called()

    def test_publication_reverifies_before_atomic_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);home=root/'results';data=home/'new/data';data.mkdir(parents=True)
            write_json(home/'active.json',{'version':'old'})
            write_json(data.parent/'manifest.json',{'version':'new','data_sha256':{}})
            write_json(data.parent/'coursework/program_acceptance.json',{'passed':True,'data_version':'new'})
            write_json(data.parent/'final_checks.json',{'active_version':'new'})
            with patch('research_completion.revised_release.HOME',home),patch('research_completion.revised_release.ROOT',root):
                with using_release(data):
                    self.assertEqual(active_data(),data)
                    self.assertEqual(active_predictions(),data.parent/'ranking')
                    self.assertEqual(read_json(home/'active.json')['version'],'old')
                with patch('research_completion.coursework.verify',side_effect=ValueError('invalid outputs')):
                    with self.assertRaises(ValueError):publish_release(data)
                self.assertEqual(read_json(home/'active.json')['version'],'old')
                with patch('research_completion.coursework.verify') as verify:
                    publish_release(data);verify.assert_called_once()
                self.assertEqual(read_json(home/'active.json')['version'],'new')
                self.assertEqual(read_json(home/'最终检查.json')['active_version'],'new')
