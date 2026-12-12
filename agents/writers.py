"""Agents 3 and 4 - the script writers.

Agent 3 "replicator": takes a topic from the analyst's topic bank and writes a
short in exactly the format that wins on the reference channel.

Agent 4 "creator": invents its own content - its own topics and recurring
series that fit the channel brand - still using the proven storytelling rules,
but not limited to the reference channel's topics.
"""
from __future__ import annotations

import json
import random

from common import DATA, SCRIPT_SCHEMA, ask_llm_json, history_topics, load_json, save_json

RULES = """HARD RULES
- 120-170 spoken words in total. Simple words. Present tense is fine.
- First sentence = the cold open: one absurd, specific action, no greeting, no question.
- Build on a REAL fact. If it is a legend or rumor, say so inside the story ("was rumored to").
- Never copy sentences from the reference examples; they show rhythm only.
- The last sentence is cut off mid-phrase so the short loops back into the first line.
- 10-16 scenes, a new scene every 3-6 seconds of speech.
- VISUAL STYLE: every person is a flat 2D cartoon with a big white round head (our fixed house style),
  drawn by our animator. Define them once in "cast" (1-4 people) with clothes colour, headwear, robe or legs.
  Pick headwear that tells who they are (crown = emperor/king, helmet = soldier/guard, pirate_hat, hard_hat =
  engineer/worker, police_cap, chef_hat, scholar_hat = scientist/teacher, hair_bun = ancient Chinese/Japanese
  official, top_hat = rich man/1800s gentleman, cap = modern guy).
- In each scene stage 0-3 cast members with an expression and action that ACT OUT the line: mockers "laugh",
  the boss is "angry" or "smug", the hero is "determined" or "talk"/"point", disasters get "shocked"/"panic".
  Set speaking=true only for the character whose quoted words are in that scene.
- background_prompt = the EMPTY location and important objects only (e.g. "palace throne room with a giant
  bronze jar with eight golden dragons"), never people. No text, letters or logos.
- Hashtags: 3-5, always include #shorts. Tags: 8-12 plain keywords.
- Title: 3-8 words, follows one of the winning title patterns."""


def _context() -> str:
    guide = load_json(DATA / "style_guide.json", {})
    examples = load_json(DATA / "reference" / "examples.json", [])[:4]
    brand = load_json(DATA / "brand.json", {})
    return f"""CHANNEL BRAND: {json.dumps(brand.get('channel', {}), ensure_ascii=False)}

STYLE GUIDE (from the analyst agent):
{json.dumps(guide, ensure_ascii=False, indent=1)}

REFERENCE SCRIPTS (rhythm and structure only - do not copy):
{json.dumps(examples, ensure_ascii=False, indent=1)}

ALREADY PUBLISHED - never repeat these facts:
{chr(10).join(history_topics()) or '(nothing yet)'}
"""


CREATOR_SCHEMA = {
    **SCRIPT_SCHEMA,
    "properties": {**SCRIPT_SCHEMA["properties"], "series_name": {"type": "string"}},
    "required": SCRIPT_SCHEMA["required"] + ["series_name"],
}

SYSTEM = ("You are a head writer for a viral faceless YouTube Shorts / TikTok storytelling channel. "
          "You write tight, punchy, factually grounded micro-stories that keep viewers to the last second.")


def replicator() -> dict:
    bank = load_json(DATA / "topic_bank.json", [])
    topic = bank.pop(0) if bank else None
    brief = (f"Write the short about this topic from the analyst:\n{json.dumps(topic, ensure_ascii=False)}"
             if topic else "Pick the strongest unused topic from the style guide's winning buckets.")
    script = ask_llm_json(SYSTEM, f"""{_context()}
You are AGENT 3 - REPLICATOR. Recreate the exact winning formula of the reference channel
(same structure, pacing, tone, title pattern) on a NEW fact.

{brief}

{RULES}""", SCRIPT_SCHEMA)
    save_json(DATA / "topic_bank.json", bank)
    script["agent"] = "replicator"
    return script


def creator() -> dict:
    notebook = load_json(DATA / "creator_notebook.json", {"series": [], "notes": []})
    series = notebook.get("series") or []
    hint = random.choice(series)["name"] if series and random.random() < 0.6 else "a brand-new idea"
    prompt = f"""{_context()}
You are AGENT 4 - CREATOR. You invent our OWN content so the channel is not a clone.
Your notebook of recurring series and ideas so far:
{json.dumps(notebook, ensure_ascii=False, indent=1)}

This time go with: {hint}.
Ideas that work for this audience: recurring series (e.g. "Rejected Inventions That Were Right",
"Loopholes That Actually Worked", "The Smartest Cheat in History"), what-if thought experiments,
"levels of" escalations, little-known jobs, everyday objects with secret purposes.
Use the same retention rules as the style guide (cold open, mockery, escalation, 'You see' reveal, loop),
but bring a fresh angle, setting or character the reference channel has not done.

{RULES}
- series_name: the recurring series this episode belongs to (reuse an existing name or invent one)."""
    script = ask_llm_json(SYSTEM, prompt, CREATOR_SCHEMA)
    script["agent"] = "creator"
    names = {s["name"] for s in series}
    if script["series_name"] not in names:
        series.append({"name": script["series_name"], "episodes": []})
    for s in series:
        if s["name"] == script["series_name"]:
            s.setdefault("episodes", []).append(script["title"])
    notebook["series"] = series
    save_json(DATA / "creator_notebook.json", notebook)
    return script
