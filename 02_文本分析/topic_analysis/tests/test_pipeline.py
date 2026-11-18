import tempfile
import unittest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace
from pathlib import Path

import numpy as np

from topic_analysis.analysis import aggregate_articles, event_topic_rows, membership_tables
from topic_analysis.common import write_jsonl
from topic_analysis.corpus import exact_chunks, make_units, merged_windows
from topic_analysis.models import clean, cluster_metrics
from topic_analysis.models import SemanticEncoder
from topic_analysis.review import evaluate_gold, validate_response


def document(doc_id="a", text="Alpha imposed sanctions. Beta lifted the ban."):
    return {"doc_id": doc_id, "text": text, "raw_text": text, "title": "Example",
            "quotes": [{"start": 0, "end": 5, "quote": "Alpha", "action_id": "action1"}],
            "dyads": ["USA->CHN", "USA->CAN"], "measure_types": ["tariff"], "phases": ["relief"],
            "source": "news.example", "year": "2024", "available_date": "2024-01-01",
            "temporal_eligible": True, "event_ids": ["e1"], "near_group": doc_id}


class SourceIntegrityTests(unittest.TestCase):
    def test_encoder_reduces_batch_on_gpu_oom_without_losing_source_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            encoder=SemanticEncoder({'output':tmp,'batch_size':64,'encode_group_size':64})
            encoder.cache=Path(tmp)/'cache';encoder.identity={'test':'oom-retry'}
            encoder.load=lambda:None
            encoder.token_chunks=lambda text:[(text,1)]
            encoder.model=MagicMock()
            encoder.model.encode.side_effect=[RuntimeError('CUDA out of memory'),np.array([[1.,0.]])]
            matrix,info=encoder.encode(['source text'])
            self.assertEqual(matrix.shape,(1,2))
            self.assertEqual(info['effective_batch_size'],32)
            self.assertTrue(np.isfinite(matrix).all())

    def test_offline_encoder_passes_snapshot_path_not_repository_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / 'cache'
            repo = cache / 'models/models--Qwen--example'
            snapshot = repo / 'snapshots/abc123'
            snapshot.mkdir(parents=True)
            (repo / 'refs').mkdir()
            (repo / 'refs/main').write_text('abc123')
            (snapshot / 'model.safetensors').touch()
            cfg = {'output': tmp, 'local_files_only': True, 'model': 'Qwen/example',
                   'model_revision': None, 'device': 'cpu', 'max_seq_length': 512}
            model = MagicMock()
            model.__getitem__.return_value.auto_model.config._commit_hash = None
            factory = MagicMock(return_value=model)
            torch = SimpleNamespace(set_num_threads=lambda n: None, get_num_threads=lambda: 8)
            encoder = SemanticEncoder(cfg)
            encoder.cache = cache
            with patch.dict('sys.modules', {'torch': torch, 'sentence_transformers': SimpleNamespace(SentenceTransformer=factory)}):
                encoder.load()
            self.assertEqual(factory.call_args.args[0], str(snapshot))
            self.assertEqual(encoder.identity['revision'], 'abc123')

    def test_chunk_offsets_cover_source_once_with_unicode(self):
        text = "First sentence 😀. Second sentence.\n第三句话。" * 10
        spans = list(exact_chunks(text, 41))
        self.assertEqual("".join(text[a:b] for a, b in spans), text)
        self.assertTrue(all(b-a <= 41 for a, b in spans))
        self.assertEqual(spans[-1][1], len(text))

    def test_overlapping_evidence_windows_merge(self):
        q = [{"start": 2, "end": 5}, {"start": 7, "end": 10}, {"start": 30, "end": 31}]
        self.assertEqual(merged_windows(q, 40, 2), [(0, 12), (28, 33)])

    def test_evidence_absence_is_not_silently_fulltext(self):
        row = document(); row["quotes"] = []
        self.assertEqual(make_units([row], "evidence", {"segment_chars": 20, "evidence_context_chars": 2}), [])
        result = aggregate_articles([row], [], np.array([]))
        self.assertEqual(result[0]["status"], "no_evidence_units")

    def test_multitopic_aggregation_and_no_cross_event_attribution(self):
        rows = [document(), document("b")]
        units = [{"doc_id": "a", "start": 0, "end": 10, "action_ids": ["action1"]},
                 {"doc_id": "a", "start": 10, "end": 40, "action_ids": ["action2"]}]
        assignments = aggregate_articles(rows, units, np.array([2, 3]))
        self.assertEqual(assignments[0]["topics"], [2, 3])
        self.assertEqual(assignments[0]["topic_weights"], {"2": .25, "3": .75})
        self.assertEqual(assignments[1]["primary_topic"], -1)
        event = {"event_id": "e1", "doc_ids": ["a"], "action_ids": ["action1"],
                 "source": "USA", "target": "CHN", "target_scope": "entity_country", "phase": "relief",
                 "temporal_eligible": True, "strict_outcome_eligible": False}
        linked = event_topic_rows(rows, units, np.array([2, 3]), [event])
        self.assertEqual([x["topic"] for x in linked], [2])

    def test_small_groups_unknown_not_zero_and_bad_dates_excluded(self):
        rows = [document(), document("b")]; rows[1]["temporal_eligible"] = False
        assignments = [{"doc_id": "a", "topics": [1]}, {"doc_id": "b", "topics": []}]
        tables = membership_tables(rows, assignments, [], {"min_group_size": 3})
        self.assertIsNone(tables["dyads"][0]["share"])
        self.assertEqual(tables["quarter"][0]["denominator_articles"], 1)
        self.assertEqual(tables["dyads"][0]["denominator_articles"], 2)

    def test_llm_invented_evidence_rejected(self):
        task = {"task": "label", "sources": [{"unit_id": "u", "text": "The ban was lifted."}]}
        output = {"label": "x", "description": "y", "mixed": False,
                  "claims": [{"text": "A claim", "evidence": [{"unit_id": "u", "quote": "The ban was imposed."}]}]}
        with self.assertRaises(ValueError):
            validate_response(task, output)
        output["claims"][0]["evidence"][0]["quote"] = "The ban was lifted."
        self.assertEqual(validate_response(task, output), output)

    def test_no_gold_no_accuracy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_jsonl(root / "gold.jsonl", [{"doc_id": "a", "split": "test", "gold_topics": None}])
            write_jsonl(root / "pred.jsonl", [{"doc_id": "a", "topics": [0]}])
            (root / "mapping.json").write_text('{"0": ["tech"]}')
            with self.assertRaisesRegex(ValueError, "No completed human"):
                evaluate_gold({"output": tmp}, root / "gold.jsonl", root / "pred.jsonl", root / "mapping.json")

    def test_all_noise_has_no_silhouette(self):
        result = cluster_metrics(np.eye(3), np.array([-1, -1, -1]), 42)
        self.assertEqual(result["topics"], 0)
        self.assertIsNone(result["silhouette_own_space"])

    def test_mask_never_modifies_source(self):
        row = document(text="The United States imposed tariffs on China.")
        masked = clean(row["text"], True)
        self.assertNotIn("China", masked)
        self.assertIn("China", row["text"])


if __name__ == "__main__":
    unittest.main()
