"""Offline end-to-end checks. Synthetic vectors are used ONLY inside temporary tests."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from topic_analysis.common import ROOT, configuration, digest, read_json, write_json, write_jsonl
from topic_analysis.experiments import run
from topic_analysis.validation import validate


class IntegrationTests(unittest.TestCase):
    def test_all_core_exports_and_evidence_variants(self):
        cfg = configuration(ROOT / "03_预测与展示/topic_analysis/config.json")
        with tempfile.TemporaryDirectory() as tmp:
            cfg.update(output=tmp, selected_k=3, k_values=[2, 3], seeds=[cfg["seed"]],
                       robustness_refits=False, min_group_size=2, bootstrap_repeats=5,
                       segment_chars=65,
                       experiments=["tfidf_document", "semantic_document", "semantic_segments", "semantic_evidence"])
            rows = []
            themes = ["chips semiconductor technology export controls", "wheat agriculture food import tariffs", "oil energy shipping asset freeze"]
            for i in range(18):
                text = f"The government announced {themes[i%3]}. The trade policy affects company number {i}."
                rows.append({"doc_id": str(i), "title": f"Document {i}", "text": text,
                             "raw_text": text, "quotes": [{"start": 0, "end": 14, "quote": text[:14], "action_id": f"a{i}"}],
                             "dyads": ["USA->CHN"], "measure_types": ["tariff"], "phases": ["new_or_upgrade"],
                             "source": "example.org", "year": "2024", "available_date": "2024-01-01",
                             "temporal_eligible": True, "language": "en", "event_ids": [],
                             "near_group": str(i), "analysis_group": str(i)})
            folder = Path(tmp)
            write_jsonl(folder / "prepared/articles.jsonl", rows)
            write_jsonl(folder / "prepared/events.jsonl", [])
            write_json(folder / "audit/input_manifest.json", {"counts": {"input": 18, "eligible": 18, "selected": 18}})

            def fake_encode(self, texts):
                # Exercises plumbing, not model quality; never saved in real output folders.
                features = np.array([np.random.default_rng(int(digest(t)[:8], 16)).normal(size=16) for t in texts])
                features /= np.linalg.norm(features, axis=1, keepdims=True)
                return features, {"backend": "synthetic_test_only"}

            with patch("topic_analysis.experiments.SemanticEncoder.encode", fake_encode):
                statuses = run(cfg)
            self.assertTrue(all(s["status"] == "complete" for s in statuses))
            result = validate(cfg)
            self.assertEqual(len(result["experiments_checked"]), 4)
            self.assertTrue((folder / "report.html").exists())
            self.assertTrue((folder / "method_agreement.csv").exists())
            self.assertIn("semantic_evidence", read_json(folder / "acceptance.json")["experiments_checked"])


if __name__ == "__main__":
    unittest.main()
