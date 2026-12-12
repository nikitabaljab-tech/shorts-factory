"""Producer - turns a script into a finished 1080x1920 vertical video.

1. Voiceover: ElevenLabs (with per-character timestamps -> exact captions).
2. Images: Pollinations.ai (free, no key) - one image per scene.
3. Edit: ffmpeg slow zoom on each image, scenes cut to the voice, big
   word-by-word captions burned in, optional quiet background music.

Voice: ElevenLabs when ELEVENLABS_API_KEY is set (best quality), otherwise the
free Microsoft Edge neural voice (EDGE_VOICE, default en-US-AndrewMultilingualNeural).
Optional: ELEVENLABS_VOICE_ID, POLLINATIONS_TOKEN.
"""
from __future__ import annotations

import base64
import json
import os
import random
import re
import subprocess
import time
import urllib.parse
from pathlib import Path

import requests
from PIL import Image, ImageDraw

from common import ASSETS, DATA, load_json

W, H, FPS = 1080, 1920, 30
BG_STYLE = ("stylized 3D cartoon environment, game-like render, soft warm cinematic lighting, rich detail, "
            "vertical 9:16 composition, empty scene with no people and no characters, open floor space in the "
            "lower half, no text, no letters, no watermark")
VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID") or "pNInz6obpgDQGcFmaJgB"  # "Adam", premade narrator
TTS_MODEL = (os.environ.get("ELEVENLABS_MODEL") or "eleven_multilingual_v2")


# ---------- voice ----------
def tts(text: str, out_mp3: Path) -> dict:
    """Returns ElevenLabs-style character alignment, whichever engine is used."""
    if os.environ.get("ELEVENLABS_API_KEY"):
        try:
            al = tts_elevenlabs(text, out_mp3)
            print("    voice: ElevenLabs")
            return al
        except Exception as e:  # bad key, quota used up, outage -> still ship the video
            print(f"    ElevenLabs failed ({type(e).__name__}: {str(e)[:200]}), using free Edge voice")
    print("    voice: Edge (free)")
    return tts_edge(text, out_mp3)


def tts_edge(text: str, out_mp3: Path) -> dict:
    import asyncio

    import edge_tts

    voice = os.environ.get("EDGE_VOICE") or "en-US-AndrewMultilingualNeural"

    async def run_once():
        comm = edge_tts.Communicate(text, voice, rate="+8%", boundary="WordBoundary")
        audio, bounds = bytearray(), []
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]
            elif chunk["type"] == "WordBoundary":
                bounds.append((chunk["text"], chunk["offset"] / 1e7, (chunk["offset"] + chunk["duration"]) / 1e7))
        return bytes(audio), bounds

    for attempt in range(4):
        try:
            audio, bounds = asyncio.run(run_once())
            break
        except Exception as e:
            print(f"    edge-tts {type(e).__name__}, retry")
            time.sleep(10 * (attempt + 1))
    else:
        raise RuntimeError("edge-tts failed 4 times")
    out_mp3.write_bytes(audio)

    # Spread word timings over the characters of the original text so the rest
    # of the pipeline (captions with punctuation, scene cuts) works unchanged.
    starts, ends = [0.0] * len(text), [0.0] * len(text)
    cursor, last = 0, 0.0
    for word, s0, e0 in bounds:
        pos = text.find(word, cursor)
        if pos < 0:
            continue
        for k in range(cursor, pos):
            starts[k] = ends[k] = last
        n = max(1, len(word))
        for k in range(len(word)):
            starts[pos + k] = s0 + (e0 - s0) * k / n
            ends[pos + k] = s0 + (e0 - s0) * (k + 1) / n
        cursor, last = pos + len(word), e0
    for k in range(cursor, len(text)):
        starts[k] = ends[k] = last
    return {"characters": list(text), "character_start_times_seconds": starts,
            "character_end_times_seconds": ends}


def tts_elevenlabs(text: str, out_mp3: Path) -> dict:
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}/with-timestamps?output_format=mp3_44100_128"
    body = {
        "text": text,
        "model_id": TTS_MODEL,
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.25,
                           "use_speaker_boost": True, "speed": 1.08},
    }
    for attempt in range(4):
        r = requests.post(url, json=body, timeout=180,
                          headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]})
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(10 * (attempt + 1))
            continue
        if not r.ok:
            raise RuntimeError(f"ElevenLabs HTTP {r.status_code}: {r.text[:300]}")
        break
    else:
        raise RuntimeError("ElevenLabs busy after 4 attempts")
    data = r.json()
    out_mp3.write_bytes(base64.b64decode(data["audio_base64"]))
    return data["alignment"]


def words_from_alignment(al: dict) -> list[dict]:
    words, cur, start, end = [], "", None, None
    for ch, s, e in zip(al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]):
        if ch.isspace():
            if cur:
                words.append({"w": cur, "s": start, "e": end})
            cur, start = "", None
            continue
        if start is None:
            start = s
        cur += ch
        end = e
    if cur:
        words.append({"w": cur, "s": start, "e": end})
    return words


# ---------- images ----------
def fallback_image(path: Path, seed: int) -> None:
    rnd = random.Random(seed)
    a = [rnd.randint(10, 80) for _ in range(3)]
    b = [rnd.randint(90, 200) for _ in range(3)]
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    img.save(path, quality=92)


def gen_image(prompt: str, style: str, path: Path, seed: int, budget_s: float = 150) -> bool:
    """Free Pollinations image. Returns False (and writes nothing) if it could not
    get one within budget_s seconds, so the caller can reuse another background."""
    full = f"{prompt}. {style}"
    url = ("https://image.pollinations.ai/prompt/" + urllib.parse.quote(full)
           + f"?width={W}&height={H}&seed={seed}&nologo=true&model=flux&enhance=false")
    headers = {}
    if os.environ.get("POLLINATIONS_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['POLLINATIONS_TOKEN']}"
    deadline = time.time() + budget_s
    attempt = 0
    while time.time() < deadline:
        attempt += 1
        try:
            r = requests.get(url, headers=headers, timeout=max(10, min(90, deadline - time.time())))
            if r.ok and r.headers.get("content-type", "").startswith("image"):
                path.write_bytes(r.content)
                Image.open(path).convert("RGB").resize((W, H)).save(path, quality=92)
                return True
            print(f"    image http {r.status_code} (try {attempt})")
        except requests.RequestException as e:
            print(f"    image error {type(e).__name__} (try {attempt})")
        time.sleep(min(8 * attempt, max(0, deadline - time.time())))
    return False


# ---------- captions ----------
def ass_time(t: float) -> str:
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def build_ass(words: list[dict], path: Path) -> None:
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        text = " ".join(x["w"] for x in cur)
        if len(cur) >= 2 or len(text) >= 10 or re.search(r"[.,!?;:]$", w["w"]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Nunito Black,96,&H00FFFFFF,&H0000E5FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,8,4,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for i, ch in enumerate(chunks):
        start = ch[0]["s"]
        end = chunks[i + 1][0]["s"] if i + 1 < len(chunks) else ch[-1]["e"] + 0.3
        text = " ".join(x["w"] for x in ch).lower().replace("{", "").replace("}", "").replace('"', "")
        # small pop-in, centred low over the characters (house caption style)
        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Cap,,0,0,0,,"
                     f"{{\\pos({W // 2},{int(H * 0.69)})\\fscx88\\fscy88\\t(0,80,\\fscx100\\fscy100)}}{text}")
    path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")


# ---------- edit ----------
def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def audio_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def scene_clip_static(img: Path, dur: float, out: Path, zoom_in: bool) -> None:
    frames = max(1, int(round(dur * FPS)))
    z = "min(1.0+0.00045*on,1.15)" if zoom_in else "max(1.15-0.00045*on,1.0)"
    vf = (f"scale={int(W * 1.5)}:{int(H * 1.5)},"
          f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
          f"format=yuv420p")
    run(["ffmpeg", "-y", "-loop", "1", "-i", str(img), "-vf", vf, "-frames:v", str(frames),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out)])


def produce(script: dict, workdir: Path) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    scenes = script["scenes"]
    narr = [s["narration"].strip() for s in scenes]
    full_text = " ".join(narr)

    print("  voice...")
    voice = workdir / "voice.mp3"
    al = tts(full_text, voice)
    (workdir / "alignment.json").write_text(json.dumps(al))
    words = words_from_alignment(al)
    total = audio_duration(voice)

    # scene start times from character offsets
    starts, offset = [], 0
    for n in narr:
        starts.append(al["character_start_times_seconds"][min(offset, len(al["characters"]) - 1)])
        offset += len(n) + 1
    starts[0] = 0.0
    durs = [(starts[i + 1] if i + 1 < len(starts) else total) - starts[i] for i in range(len(starts))]

    from animator import render_scene

    style = load_json(DATA / "style_guide.json", {}).get("background_style", BG_STYLE)
    cast = {c["name"]: c for c in script.get("cast", [])}
    base_seed = random.randint(1, 10_000_000)
    clips, last_bg = [], None
    for i, (s, d) in enumerate(zip(scenes, durs)):
        d = max(d, 0.4)
        names = ", ".join(f"{c['name']}:{c.get('action')}" for c in s.get("characters", []))
        print(f"  scene {i + 1}/{len(scenes)} ({d:.1f}s) {names}")
        img = workdir / f"bg_{i:02d}.jpg"
        if not gen_image(s.get("background_prompt") or s.get("image_prompt", ""), style, img, base_seed + i):
            if last_bg:
                print("    image failed, reusing previous background")
                img = last_bg
            else:
                print("    image failed, using gradient background")
                fallback_image(img, base_seed + i)
        last_bg = img
        clip = workdir / f"clip_{i:02d}.mp4"
        render_scene(img, s, cast, d, [(0.0, d)], clip, zoom_in=(i % 2 == 0))
        clips.append(clip)
        time.sleep(3)  # be polite to the free image API

    concat = workdir / "concat.txt"
    concat.write_text("".join(f"file '{c.name}'\n" for c in clips))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(workdir / "visual.mp4")])

    build_ass(words, workdir / "captions.ass")

    final = workdir / "video.mp4"
    music = sorted((ASSETS / "music").glob("*.mp3"))
    fonts = ASSETS / "fonts"
    vf = f"ass={workdir / 'captions.ass'}:fontsdir={fonts}"
    cmd = ["ffmpeg", "-y", "-i", str(workdir / "visual.mp4"), "-i", str(voice)]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(random.choice(music)),
                "-filter_complex",
                f"[0:v]{vf}[v];[2:a]volume=0.09[m];[1:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
                "-map", "[v]", "-map", "[a]"]
    else:
        cmd += ["-vf", vf, "-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.2f}", "-movflags", "+faststart", str(final)]
    run(cmd)
    print(f"  done: {final} ({total:.1f}s)")
    return final
