"""Shared helpers for all agents: paths, JSON state, and the Claude call."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "out"
ASSETS = ROOT / "assets"

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ask_claude_json(system: str, prompt: str, schema: dict, effort: str = "high") -> dict:
    """One Claude call that must return JSON matching `schema`.

    Uses structured outputs, adaptive thinking (always on for this model) and the
    server-side refusal fallback, so a safety decline is retried on another model.
    """
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=32000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={
            "effort": effort,
            "format": {"type": "json_schema", "schema": schema},
        },
        system=system,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        msg = stream.get_final_message()

    if msg.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined the request: {msg.stop_details}")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError("Claude hit max_tokens before finishing the JSON")
    text = "".join(b.text for b in msg.content if b.type == "text")
    return json.loads(text)


# JSON schema every script-writing agent must return.
SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "YouTube title, 3-8 words, Title Case"},
        "topic_key": {"type": "string", "description": "short unique slug of the underlying fact, e.g. 'storm-oil'"},
        "fact_check": {"type": "string", "description": "1-2 sentences: the real fact the story is built on and how sure we are"},
        "scenes": {
            "type": "array",
            "description": "8-16 scenes; narration of all scenes joined is the full voiceover",
            "items": {
                "type": "object",
                "properties": {
                    "narration": {"type": "string", "description": "1-2 spoken sentences"},
                    "image_prompt": {"type": "string", "description": "English visual description of this moment, no text in image"},
                },
                "required": ["narration", "image_prompt"],
                "additionalProperties": False,
            },
        },
        "description": {"type": "string", "description": "YouTube/TikTok description, 1-2 sentences + a question to drive comments"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "topic_key", "fact_check", "scenes", "description", "hashtags", "tags"],
    "additionalProperties": False,
}


def history_topics(limit: int = 300) -> list[str]:
    hist = load_json(DATA / "history.json", [])
    return [f"{h['topic_key']} | {h['title']}" for h in hist[-limit:]]
