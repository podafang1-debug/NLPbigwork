"""Use the optional isolated CUDA installation without replacing CPU dependencies.

Usage: .venv/Scripts/python -m topic_analysis.gpu run
"""
from pathlib import Path
import sys


def main():
    runtime = Path(__file__).resolve().parents[2] / ".gpu_runtime"
    if not (runtime / "torch").is_dir():
        raise SystemExit("Isolated CUDA runtime not installed: .gpu_runtime/torch")
    sys.path.insert(0, str(runtime))
    import torch
    if not torch.cuda.is_available():
        raise SystemExit(f"CUDA unavailable with {torch.__version__}; use the normal CPU entry point.")
    print(f"CUDA runtime: {torch.__version__}; GPU: {torch.cuda.get_device_name(0)}", flush=True)
    from .__main__ import main as cli
    cli()


if __name__ == "__main__":
    main()
