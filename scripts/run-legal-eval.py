#!/usr/bin/env python3
"""Run the LexAgent hybrid RAG evaluation lane and print Markdown + JSON.

Strict ₹0 / offline: synthetic fixture corpus, local subword dense embedder,
no live API, no neural embedding claim, publication_allowed=false.

Usage:
    .venv/bin/python scripts/run-legal-eval.py [--db-path PATH] [--fixture PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lexagent.legal_eval import format_markdown_report, run_evaluation


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db-path",
        default=None,
        help="SQLite path for the eval corpus (default: fresh tempfile DB)",
    )
    parser.add_argument(
        "--fixture",
        default=None,
        help="Fixture JSON path (default: tests/fixtures/legal_eval_fixture.json)",
    )
    args = parser.parse_args(argv)

    results = run_evaluation(db_path=args.db_path, fixture_path=args.fixture)
    print(format_markdown_report(results))
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
