"""Agent 2 - Analyst.

Studies the reference channel (default @RicksClips3000): pulls every short with
its view count, grabs transcripts of the top performers, and asks Claude to
refresh data/style_guide.json and data/topic_bank.json. Runs weekly.

Needs: YOUTUBE_API_KEY (YouTube Data API v3 key), ANTHROPIC_API_KEY.
Transcripts are best effort: YouTube sometimes blocks cloud IPs, then the
analyst works from titles + view counts + the existing reference examples.
"""
from __future__ import annotations

import json
import os
import re
import sys

import requests

from common import DATA, ask_claude_json, load_json, now_iso, save_json

API = "https://www.googleapis.com/youtube/v3"
HANDLE = os.environ.get("REFERENCE_CHANNEL", "@RicksClips3000")


def yt(endpoint: str, **params):
    params["key"] = os.environ["YOUTUBE_API_KEY"]
    r = requests.get(f"{API}/{endpoint}", params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def iso_duration_seconds(d: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def fetch_channel_videos(handle: str) -> list[dict]:
    ch = yt("channels", forHandle=handle, part="contentDetails,statistics,snippet")
    item = ch["items"][0]
    uploads = item["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while True:
        page = yt("playlistItems", playlistId=uploads, part="contentDetails", maxResults=50,
                  **({"pageToken": token} if token else {}))
        ids += [i["contentDetails"]["videoId"] for i in page["items"]]
        token = page.get("nextPageToken")
        if not token or len(ids) >= 500:
            break
    videos = []
    for i in range(0, len(ids), 50):
        batch = yt("videos", id=",".join(ids[i:i + 50]), part="snippet,statistics,contentDetails")
        for v in batch["items"]:
            videos.append({
                "id": v["id"],
                "title": v["snippet"]["title"],
                "published": v["snippet"]["publishedAt"],
                "views": int(v["statistics"].get("viewCount", 0)),
                "likes": int(v["statistics"].get("likeCount", 0)),
                "comments": int(v["statistics"].get("commentCount", 0)),
                "seconds": iso_duration_seconds(v["contentDetails"]["duration"]),
            })
    videos.sort(key=lambda v: v["views"], reverse=True)
    return videos


def fetch_transcript(video_id: str) -> str | None:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=["en"])
        return " ".join(s.text for s in fetched).replace("[music]", "").replace("  ", " ")
    except Exception as e:  # blocked IP, no captions, etc.
        print(f"  transcript {video_id}: {type(e).__name__}", file=sys.stderr)
        return None


STYLE_SCHEMA = {
    "type": "object",
    "properties": {
        "style_guide_json": {"type": "string", "description": "the full updated style guide as a JSON string, same keys as the old one"},
        "new_topics": {
            "type": "array",
            "description": "30 fresh topic ideas in the winning buckets, not covered by the reference channel or our history",
            "items": {
                "type": "object",
                "properties": {
                    "topic_key": {"type": "string"},
                    "working_title": {"type": "string"},
                    "core_fact": {"type": "string"},
                    "bucket": {"type": "string"},
                },
                "required": ["topic_key", "working_title", "core_fact", "bucket"],
                "additionalProperties": False,
            },
        },
        "report": {"type": "string", "description": "short human report in Russian: what works now, what changed since last week"},
    },
    "required": ["style_guide_json", "new_topics", "report"],
    "additionalProperties": False,
}


def main() -> None:
    print(f"Analyst: studying {HANDLE}")
    videos = fetch_channel_videos(HANDLE)
    save_json(DATA / "reference" / "videos.json", videos)
    print(f"  {len(videos)} videos")

    examples = load_json(DATA / "reference" / "examples.json", [])
    known = {e["title"] for e in examples}
    for v in videos[:15]:
        if v["title"] in known or v["seconds"] > 180:
            continue
        text = fetch_transcript(v["id"])
        if text:
            examples.append({"title": v["title"], "views": v["views"], "script": text})
            known.add(v["title"])
    examples.sort(key=lambda e: e["views"], reverse=True)
    save_json(DATA / "reference" / "examples.json", examples[:25])

    newest = sorted(videos, key=lambda v: v["published"], reverse=True)[:20]
    if os.environ.get("OWN_CHANNEL_HANDLE"):  # learn from our own results too
        try:
            save_json(DATA / "performance.json", fetch_channel_videos(os.environ["OWN_CHANNEL_HANDLE"]))
        except Exception as e:
            print(f"  own channel stats failed: {e}", file=sys.stderr)
    own = load_json(DATA / "performance.json", [])
    prompt = f"""You are the analyst agent of a faceless YouTube Shorts studio.
Reference channel: {HANDLE}.

CURRENT STYLE GUIDE:
{json.dumps(load_json(DATA / 'style_guide.json', {}), ensure_ascii=False, indent=1)}

TOP 40 SHORTS BY VIEWS (title, views, seconds, published):
{json.dumps([[v['title'], v['views'], v['seconds'], v['published'][:10]] for v in videos[:40]], ensure_ascii=False)}

NEWEST 20 SHORTS (to see what they are testing now):
{json.dumps([[v['title'], v['views'], v['published'][:10]] for v in newest], ensure_ascii=False)}

TRANSCRIPTS OF TOP SHORTS:
{json.dumps(examples[:12], ensure_ascii=False)}

OUR OWN CHANNEL PERFORMANCE (may be empty):
{json.dumps(own[-60:], ensure_ascii=False)}

TOPICS WE ALREADY USED (do not repeat):
{json.dumps([h.get('topic_key') for h in load_json(DATA / 'history.json', [])], ensure_ascii=False)}

Update the style guide: keep what is still true, sharpen the formula with what the data shows
(which title patterns, topic buckets and story structures get the most views; what our own
channel learned). Set "updated" to today and "updated_by" to "analyst agent".
Then propose 30 new topics built on REAL, checkable facts."""
    result = ask_claude_json(
        system="You analyze short-form video performance data and turn it into precise, actionable creative rules.",
        prompt=prompt,
        schema=STYLE_SCHEMA,
    )
    guide = json.loads(result["style_guide_json"])
    guide["updated"] = now_iso()[:10]
    save_json(DATA / "style_guide.json", guide)

    bank = load_json(DATA / "topic_bank.json", [])
    used = {t["topic_key"] for t in bank} | {h["topic_key"] for h in load_json(DATA / "history.json", [])}
    bank += [t for t in result["new_topics"] if t["topic_key"] not in used]
    save_json(DATA / "topic_bank.json", bank)

    (DATA / "analyst_report.md").write_text(f"# Отчёт аналитика {now_iso()[:10]}\n\n{result['report']}\n", encoding="utf-8")
    print("Analyst: style guide and topic bank updated")


if __name__ == "__main__":
    main()
