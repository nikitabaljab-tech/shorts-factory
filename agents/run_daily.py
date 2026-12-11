"""Orchestrator - one run = one new short.

GitHub Actions calls this 3 times a day. Each run picks which writer agent
goes next (replicator / creator, by CREATOR_SHARE), produces the video,
publishes it and records it in data/history.json so nothing repeats.

    python agents/run_daily.py            # full run
    python agents/run_daily.py --dry-run  # script only, no voice/video/upload
    python agents/run_daily.py --agent creator
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys

from common import DATA, OUT, load_json, now_iso, save_json


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", choices=["replicator", "creator"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-publish", action="store_true")
    args = ap.parse_args()

    from writers import creator, replicator

    share = float((os.environ.get("CREATOR_SHARE") or "0.34"))  # ~1 of 3 daily videos is original
    agent = args.agent or ("creator" if random.random() < share else "replicator")
    print(f"Writer agent: {agent}")
    script = creator() if agent == "creator" else replicator()
    words = len(" ".join(s["narration"] for s in script["scenes"]).split())
    print(f"  '{script['title']}' - {len(script['scenes'])} scenes, {words} words")

    slug = re.sub(r"[^a-z0-9]+", "-", script["title"].lower()).strip("-")[:50]
    workdir = OUT / f"{now_iso()[:10]}-{slug}"
    workdir.mkdir(parents=True, exist_ok=True)
    save_json(workdir / "script.json", script)
    if args.dry_run:
        print(json.dumps(script, ensure_ascii=False, indent=2))
        return 0

    from producer import produce
    video = produce(script, workdir)

    links = {}
    if not args.no_publish:
        from publisher import publish_all
        links = publish_all(video, script)

    hist = load_json(DATA / "history.json", [])
    hist.append({
        "date": now_iso(),
        "agent": agent,
        "title": script["title"],
        "topic_key": script["topic_key"],
        "series": script.get("series_name"),
        "links": links,
    })
    save_json(DATA / "history.json", hist)
    print("Run complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
