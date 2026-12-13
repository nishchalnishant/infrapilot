"""Evaluation harness (CLAUDE.md section 6). Data lives in the repo-level `evals/` dir."""

from pathlib import Path

# api/src/infrapilot/evals/__init__.py -> repo root is four parents up from this dir.
EVALS_DIR = Path(__file__).resolve().parents[4] / "evals"
