"""Shared helpers for all agents: paths, JSON state, and the LLM call.

LLM backend, first one available wins:
  ANTHROPIC_API_KEY -> Claude (best quality)
  GEMINI_API_KEY    -> Google Gemini (free key at aistudio.google.com, no card)
  nothing           -> Pollinations.ai text API (free, no key, lower quality)
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import re
import time

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "out"
ASSETS = ROOT / "assets"

MODEL = (os.environ.get("CLAUDE_MODEL") or "claude-opus-5-5")


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ask_llm_json(system: str, prompt: str, schema: dict, effort: str = "high") -> dict:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return ask_claude_json(system, prompt, schema, effort)
    full = (f"{prompt}\n\nReturn ONLY one JSON object (no markdown, no comments) that matches "
            f"this JSON schema exactly:\n{json.dumps(schema)}")
    # Each attempt uses the next backend: Gemini models first (when a key exists),
    # then the free Pollinations API, so one overloaded service can't stop a run.
    plan = []
    if os.environ.get("GEMINI_API_KEY"):
        main = os.environ.get("GEMINI_MODEL") or "gemini-flash-latest"
        plan += [("gemini", main), ("gemini", "gemini-flash-lite-latest"), ("gemini", main)]
    plan += [("pollinations", None), ("pollinations", None)]
    last_err = None
    for attempt, (backend, model) in enumerate(plan):
        try:
            text = _gemini(system, full, model) if backend == "gemini" else _pollinations(system, full)
            data = _extract_json(text)
            missing = [k for k in schema.get("required", []) if k not in data]
            if missing:
                raise ValueError(f"missing keys {missing}")
            print(f"  llm: {backend} {model or ''}".rstrip())
            return data
        except Exception as e:
            last_err = e
            print(f"  llm attempt {attempt + 1} ({backend} {model or ''}) failed: {type(e).__name__}: {str(e)[:200]}")
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"LLM failed: {last_err}")


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def _gemini(system: str, prompt: str, model: str) -> str:
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 1.0},
        },
        timeout=300,
    )
    r.raise_for_status()
    return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])


def _pollinations(system: str, prompt: str) -> str:
    headers = {}
    if os.environ.get("POLLINATIONS_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['POLLINATIONS_TOKEN']}"
    r = requests.post(
        "https://text.pollinations.ai/openai",
        headers=headers,
        json={
            "model": (os.environ.get("POLLINATIONS_TEXT_MODEL") or "openai"),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
        },
        timeout=300,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def ask_claude_json(system: str, prompt: str, schema: dict, effort: str = "high") -> dict:
    """One Claude call that must return JSON matching `schema`.

    Uses structured outputs, adaptive thinking (always on for this model) and the
    server-side refusal fallback, so a safety decline is retried on another model.
    """
    import anthropic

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
EXPRESSIONS = ["neutral", "happy", "laugh", "angry", "shocked", "smug", "sad", "worried", "determined"]
ACTIONS = ["idle", "talk", "laugh", "point", "panic", "walk", "shrug", "cheer", "facepalm"]
HEADWEAR = ["none", "short_hair", "hair_bun", "cap", "crown", "helmet", "top_hat", "hard_hat",
            "pirate_hat", "scholar_hat", "chef_hat", "bandana", "police_cap", "long_hair"]

SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "YouTube title, 3-8 words, Title Case"},
        "topic_key": {"type": "string", "description": "short unique slug of the underlying fact, e.g. 'storm-oil'"},
        "fact_check": {"type": "string", "description": "1-2 sentences: the real fact the story is built on and how sure we are"},
        "cast": {
            "type": "array",
            "description": "1-4 cartoon characters of this story (white round head stick-figure style)",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "short id, e.g. 'Inventor', 'Emperor', 'Guard'"},
                    "outfit_color": {"type": "string", "description": "hex colour of clothes, e.g. #2f5fb3"},
                    "headwear": {"type": "string", "enum": HEADWEAR},
                    "robe": {"type": "boolean", "description": "true = long robe/dress to the ground, false = body + legs"},
                },
                "required": ["name", "outfit_color", "headwear", "robe"],
                "additionalProperties": False,
            },
        },
        "scenes": {
            "type": "array",
            "description": "10-16 scenes; narration of all scenes joined is the full voiceover",
            "items": {
                "type": "object",
                "properties": {
                    "narration": {"type": "string", "description": "1-2 spoken sentences"},
                    "background_prompt": {"type": "string", "description": "English description of the EMPTY location/props for this moment, no people"},
                    "characters": {
                        "type": "array",
                        "description": "0-3 cast members visible in this scene, left to right",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "expression": {"type": "string", "enum": EXPRESSIONS},
                                "action": {"type": "string", "enum": ACTIONS},
                                "speaking": {"type": "boolean", "description": "true if this character's own words are in this scene's narration"},
                            },
                            "required": ["name", "expression", "action", "speaking"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["narration", "background_prompt", "characters"],
                "additionalProperties": False,
            },
        },
        "description": {"type": "string", "description": "YouTube/TikTok description, 1-2 sentences + a question to drive comments"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "topic_key", "fact_check", "cast", "scenes", "description", "hashtags", "tags"],
    "additionalProperties": False,
}


def history_topics(limit: int = 300) -> list[str]:
    hist = load_json(DATA / "history.json", [])
    return [f"{h['topic_key']} | {h['title']}" for h in hist[-limit:]]
