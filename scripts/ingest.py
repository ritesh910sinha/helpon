"""Ingest documents into the vector store.

Usage:
  python scripts/ingest.py --source data/raw                       # local files (full sync)
  python scripts/ingest.py --source magento                        # Magento store (full sync)
  python scripts/ingest.py --source magento --since-last-sync      # only changes since last run
  python scripts/ingest.py --source magento --dry-run --limit 5    # preview text, no OpenAI/Qdrant calls

A full run (no --limit, no --since-last-sync) also PRUNES: chunks of the same source that
were not seen in this run (deleted/disabled products, removed files) are deleted.
"""
import argparse
import json
import os
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path

from helpon.core.config import ROOT_DIR, get_settings
from helpon.core.logging import setup_logging
from helpon.ingestion.loaders import load_directory
from helpon.ingestion.pipeline import run_ingestion

# HELPON_DATA_DIR is set in Docker; locally the project's data/ folder is used
STATE_FILE = Path(os.getenv("HELPON_DATA_DIR", str(ROOT_DIR / "data"))) / "processed" / "sync_state.json"


def origin_for(source: str) -> str:
    return "magento" if source == "magento" else f"files:{Path(source).as_posix().rstrip('/')}"


def load_state() -> dict:
    return json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2))


def build_documents(source: str, since: str | None):
    if source == "magento":
        from helpon.ingestion.magento.loader import load_magento
        return load_magento(since=since)
    exts = get_settings().section("ingestion").get("supported_extensions", [".txt"])
    return load_directory(Path(source), exts)


if __name__ == "__main__":
    setup_logging()
    p = argparse.ArgumentParser()
    p.add_argument("--source", default="data/raw", help="a folder path, or 'magento'")
    p.add_argument("--limit", type=int, help="only the first N documents (testing; disables pruning)")
    p.add_argument("--dry-run", action="store_true", help="print documents, skip embedding/storing")
    p.add_argument("--since-last-sync", action="store_true",
                   help="Magento only: load items changed since the last successful run")
    p.add_argument("--no-prune", action="store_true", help="never delete chunks not seen in this run")
    args = p.parse_args()

    settings = get_settings()
    origin = origin_for(args.source)
    state_key = f"{settings.qdrant_collection}:{origin}"
    state = load_state()
    since = state.get(state_key, {}).get("last_run") if args.since_last_sync else None
    if args.since_last_sync and args.source != "magento":
        raise SystemExit("--since-last-sync is only supported for --source magento")
    if args.since_last_sync and not since:
        print("No previous sync found: running a full sync.")

    started = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")   # Magento's UTC format
    docs = build_documents(args.source, since)
    if args.limit:
        docs = islice(docs, args.limit)

    if args.dry_run:
        for i, d in enumerate(docs, 1):
            print(f"\n=== [{i}] {d.source}  {d.metadata}\n{d.text[:1200]}")
        raise SystemExit(0)

    full_run = not args.limit and not since
    prune = full_run and not args.no_prune
    total = run_ingestion(docs, origin=origin, prune=prune)
    previous_full = state.get(state_key, {}).get("last_full_run")
    state[state_key] = {"last_run": started, "last_full_run": started if full_run else previous_full}
    if not args.limit:
        save_state(state)
    if full_run:
        mode = "full sync + prune" if prune else "full sync"
    else:
        mode = "delta sync" if since else "partial run"
    print(f"Ingested {total} chunks ({mode}).")
