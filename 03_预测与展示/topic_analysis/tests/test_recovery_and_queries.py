import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from downstream.server import Store
from research_completion import restoration
from topic_analysis.common import ROOT


class RecoveryTests(unittest.TestCase):
    def test_restore_preflights_every_target_and_reassembles_parts(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);parts=[];archives={}
            for i,content in enumerate([b'first\r\n',b'second\n']):
                archive=root/f'{i}.zip'
                with zipfile.ZipFile(archive,'w') as z:z.writestr('payload',content)
                archives[archive]=restoration.sha(archive);parts.append((archive,'payload'))
            body=b'first\r\nsecond\n'
            records=[{'path':'data/body.txt','sha256':hashlib.sha256(body).hexdigest(),'bytes':len(body),'parts':parts},
                     {'path':'data/conflict.txt','sha256':hashlib.sha256(body).hexdigest(),'bytes':len(body),'parts':parts}]
            (root/'data').mkdir();(root/'data/conflict.txt').write_bytes(b'keep this')
            with patch.object(restoration,'plan',return_value=(records,archives)):
                with self.assertRaisesRegex(ValueError,'未覆盖'):restoration.restore(root)
                self.assertFalse((root/'data/body.txt').exists())
                self.assertEqual((root/'data/conflict.txt').read_bytes(),b'keep this')
                (root/'data/conflict.txt').unlink()
                self.assertEqual(restoration.restore(root)['restored_files'],2)
                stamp=(root/'data/body.txt').stat().st_mtime_ns
                self.assertEqual(restoration.restore(root)['restored_files'],0)
                self.assertEqual((root/'data/body.txt').read_bytes(),body)
                self.assertEqual((root/'data/body.txt').stat().st_mtime_ns,stamp)

    def test_damaged_archive_cannot_create_a_partial_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);archive=root/'broken.zip';archive.write_bytes(b'bad')
            records=[{'path':'new.txt','sha256':'0','bytes':1,'parts':[(archive,'payload')]}]
            with patch.object(restoration,'plan',return_value=(records,{archive:'wrong'})):
                with self.assertRaises(ValueError):restoration.restore(root)
            self.assertFalse((root/'new.txt').exists())

    def test_restore_paths_cannot_escape_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):restoration.inside(Path(directory),'../outside')

    def test_lightweight_verify_and_processing_need_no_site_packages(self):
        result=subprocess.run([sys.executable,'-S','-c',
            'import run; from downstream.server import Store; s=Store(); '
            'assert s.query("/v1/processing",{})["counts"]["articles"]>0; '
            'from research_completion.coursework import verify; verify()'],
            cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stderr)


class QueryValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.store=Store()

    def test_bad_parameters_are_errors_instead_of_empty_data(self):
        for query in [{'as_of_date':'bad'},{'as_of_date':'20260230'}, {'phase':'wrong'},
                      {'source':'CHINA'}, {'core7':'yes'}, {'target_scope':'wrong'},
                      {'start':'2026-09-01','end':'2026-01-01'},
                      {'from':'2026-01-01','start':'2025-01-01'}]:
            with self.subTest(query=query),self.assertRaises(ValueError):
                self.store.query('/v1/count-predictions',query)

    def test_unavailable_date_and_valid_empty_filter_are_distinct(self):
        unavailable=self.store.query('/v1/count-predictions',{'as_of_date':'2099-01-01'})
        self.assertEqual(unavailable['status'],'date_unavailable')
        self.assertTrue(unavailable['available_dates']);self.assertTrue(unavailable['message'])
        empty=self.store.query('/v1/count-predictions',{'source':'USA','target':'USA'})
        self.assertEqual(empty['status'],'no_data')
        self.assertFalse(empty['items'])

    def test_latest_ranking_is_distinct_from_latest_complete_count(self):
        count=self.store.query('/v1/count-predictions',{})
        rank=self.store.query('/v1/predictions',{})
        common=set(count['available_dates'])&set(rank['available_dates'])
        self.assertTrue(common)
        self.assertGreater(rank['as_of_date'],max(common))
        synchronized=self.store.query('/v1/predictions',{'as_of_date':max(common)})
        self.assertEqual(synchronized['as_of_date'],max(common))
