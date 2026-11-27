from __future__ import annotations

import argparse
from pathlib import Path

from .common import ROOT, configuration, read_json, write_json


def main():
    parser = argparse.ArgumentParser(description="Evidence-linked sanctions topic analysis")
    parser.add_argument("command", choices=["prepare", "run", "review", "report", "online", "download-model", "llm", "evaluate-ratings", "evaluate-gold", "validate"])
    parser.add_argument("--config", default=str(Path(__file__).with_name("config.json")))
    parser.add_argument("--output")
    parser.add_argument("--sample-size", type=int)
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--allow-partial", action="store_true", help="Explicitly allow failed experiments; still recorded as failed")
    parser.add_argument("--allow-download", action="store_true")
    parser.add_argument("--experiment", default="semantic_segments")
    parser.add_argument("--mode", choices=["label", "summary", "discover", "assign", "judge"], default="label")
    parser.add_argument("--call", action="store_true", help="Actually call configured external LLM; default exports requests only")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--ratings")
    parser.add_argument("--split", choices=["development", "test"], default="test")
    parser.add_argument("--gold")
    parser.add_argument("--predictions")
    parser.add_argument("--mapping")
    parser.add_argument("--taxonomy")
    args = parser.parse_args()
    overrides = {}
    if args.output:
        overrides["output"] = args.output
    if args.sample_size is not None:
        if args.sample_size < 0:
            parser.error("sample-size must be nonnegative; 0 means all eligible documents")
        overrides["sample_size"] = args.sample_size
    if args.allow_download:
        overrides["local_files_only"] = False
    cfg = configuration(args.config, overrides)
    out = Path(cfg["output"])
    if args.command == "prepare":
        from .corpus import prepare
        prepare(cfg)
        write_json(out / "effective_config.json", cfg)
    elif args.command == "download-model":
        from huggingface_hub import snapshot_download
        folder = snapshot_download(cfg["model"], revision=cfg["model_revision"],
                    cache_dir=str(out.parent / ".topic_cache/models"),
                    allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.jinja"],
                    ignore_patterns=["onnx/*", "openvino/*"])
        print("Model snapshot:", folder)
        write_json(out / "audit/model_download.json", {"model": cfg["model"], "snapshot": folder})
    else:
        if not (out / "effective_config.json").exists():
            parser.error("Run prepare first with the same --output")
        prepared = read_json(out / "effective_config.json")
        # Output's frozen config is authoritative after preparation.
        if args.sample_size is not None and prepared["sample_size"] != args.sample_size:
            parser.error("Sample size differs from prepared data; rerun prepare in a new output directory")
        cfg = prepared
        if args.allow_download:
            cfg["local_files_only"] = False
        if args.command == "run":
            from .experiments import run
            run(cfg, args.baseline_only, args.allow_partial)
        elif args.command == "review":
            from .review import export_review
            export_review(cfg)
        elif args.command == "report":
            from .analysis import report
            report(cfg)
        elif args.command == "online":
            from .experiments import online
            online(cfg)
        elif args.command == "llm":
            from .review import assignment_requests, call_llm, requests_for_run
            if args.limit <= 0:
                parser.error("limit must be positive")
            if args.mode == "assign":
                if not args.taxonomy:
                    parser.error("assign requires --taxonomy")
                requests = assignment_requests(cfg, args.experiment, args.taxonomy, args.limit)
            else:
                requests = requests_for_run(cfg, args.experiment, args.mode, args.limit)
            print(f"Exported {len(requests)} requests; calls={args.call}")
            if args.call:
                results = call_llm(cfg, requests, args.limit)
                write_json(out / "llm_results" / f"{args.experiment}_{args.mode}_index.json", results)
        elif args.command == "evaluate-ratings":
            if not args.ratings:
                parser.error("--ratings required")
            from .review import evaluate_ratings
            print(evaluate_ratings(cfg, args.ratings, args.split))
        elif args.command == "evaluate-gold":
            if not all([args.gold, args.predictions, args.mapping]):
                parser.error("--gold --predictions --mapping required")
            from .review import evaluate_gold
            print(evaluate_gold(cfg, args.gold, args.predictions, args.mapping))
        elif args.command == "validate":
            from .validation import validate
            print(validate(cfg))


if __name__ == "__main__":
    main()
