"""Retrieval eval.   python scripts/evaluate.py [--mode full|plain]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make `evaluation` importable

from evaluation.run_eval import main  # noqa: E402
from helpon.core.logging import setup_logging  # noqa: E402

if __name__ == "__main__":
    setup_logging()
    main()
