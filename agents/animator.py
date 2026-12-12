"""Animator - draws and animates the channel's cartoon characters.

Style: flat 2D characters with a big white round head, simple face, thick black
outline, capsule body in coloured clothes and stick arms/legs, standing over a
detailed AI-painted background. Every frame is drawn here in Python, so the
cast looks identical in every scene and actually moves: idle bob, blinking,
lip-flap while talking, laughing with tears, pointing, panicking, walking.

Public API:
    render_scene(bg_path, scene, cast, start, dur, talk_windows, out_mp4)
"""
from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

W, H, FPS = 1080, 1920, 30
SS = 2            # supersampling factor for smooth edges
R = 120           # head radius in output pixels at scale 1.0
INK = (24, 24, 28, 255)
WHITE = (255, 255, 255, 255)
GROUND_Y = 0.80   # where feet stand, as a fraction of frame height

from common import ACTIONS, EXPRESSIONS, HEADWEAR  # noqa: E402,F401  (shared with the script schema)


def hexrgba(h: str, a: int = 255) -> tuple:
    h = (h or "#4a7bd1").lstrip("#")
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (a,)
    except ValueError:
        return (74, 123, 209, a)


def darker(c: tuple, k: float = 0.72) -> tuple:
    return tuple(int(v * k) for v in c[:3]) + (255,)


# ---------------------------------------------------------------- drawing ----
class Pen:
    """Coordinates are in head-radius units relative to the character origin
    (centre of the head), y grows downwards. Everything is drawn at SS scale."""

    def __init__(self, draw: ImageDraw.ImageDraw, ox: float, oy: float, r: float):
        self.d, self.ox, self.oy, self.r = draw, ox, oy, r

    def p(self, x, y):
        return (self.ox + x * self.r, self.oy + y * self.r)

    def w(self, t):
        return max(1, int(t * self.r))

    def line(self, pts, width, fill=INK):
        pts = [self.p(*q) for q in pts]
        self.d.line(pts, fill=fill, width=self.w(width), joint="curve")
        rr = self.w(width) / 2
        for x, y in (pts[0], pts[-1]):
            self.d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=fill)

    def ellipse(self, cx, cy, rx, ry, fill=None, outline=INK, width=0.07):
        a, b = self.p(cx - rx, cy - ry), self.p(cx + rx, cy + ry)
        self.d.ellipse([a, b], fill=fill, outline=outline if width else None, width=self.w(width) if width else 0)

    def rrect(self, x0, y0, x1, y1, rad, fill, width=0.07):
        self.d.rounded_rectangle([self.p(x0, y0), self.p(x1, y1)], radius=self.w(rad), fill=fill,
                                 outline=INK, width=self.w(width))

    def poly(self, pts, fill, width=0.07):
        pp = [self.p(*q) for q in pts]
        self.d.polygon(pp, fill=fill)
        self.d.line(pp + [pp[0]], fill=INK, width=self.w(width), joint="curve")

    def arc(self, cx, cy, rx, ry, start, end, width):
        self.d.arc([self.p(cx - rx, cy - ry), self.p(cx + rx, cy + ry)], start, end, fill=INK, width=self.w(width))

    def chord(self, cx, cy, rx, ry, start, end, fill):
        self.d.chord([self.p(cx - rx, cy - ry), self.p(cx + rx, cy + ry)], start, end, fill=fill)


def draw_face(pen: Pen, expr: str, t: float, talking: bool, blink: bool, look: float):
    ex = look * 0.12  # eyes shift toward where the character looks
    # ---- eyes
    if expr in ("happy", "laugh"):
        for sx in (-0.33, 0.33):
            pen.arc(sx + ex, -0.05, 0.16, 0.13, 200, 340, 0.07)
    elif blink and expr not in ("shocked",):
        for sx in (-0.33, 0.33):
            pen.line([(sx - 0.13 + ex, -0.05), (sx + 0.13 + ex, -0.05)], 0.07)
    elif expr == "smug":
        for sx in (-0.33, 0.33):
            pen.line([(sx - 0.15 + ex, -0.08), (sx + 0.15 + ex, -0.08)], 0.07)
            pen.line([(sx - 0.11 + ex, -0.02), (sx + 0.11 + ex, -0.02)], 0.06)
    elif expr == "shocked":
        for sx in (-0.33, 0.33):
            pen.ellipse(sx + ex, -0.08, 0.15, 0.17, fill=WHITE, width=0.06)
            pen.ellipse(sx + ex * 1.5, -0.06, 0.06, 0.06, fill=INK, width=0)
    else:
        for sx in (-0.33, 0.33):
            pen.ellipse(sx + ex, -0.06, 0.065, 0.08, fill=INK, width=0)
    # ---- brows
    if expr == "angry":
        pen.line([(-0.52 + ex, -0.32), (-0.18 + ex, -0.2)], 0.07)
        pen.line([(0.52 + ex, -0.32), (0.18 + ex, -0.2)], 0.07)
    elif expr in ("worried", "sad"):
        pen.line([(-0.5 + ex, -0.22), (-0.2 + ex, -0.33)], 0.06)
        pen.line([(0.5 + ex, -0.22), (0.2 + ex, -0.33)], 0.06)
    elif expr == "determined":
        pen.line([(-0.5 + ex, -0.28), (-0.17 + ex, -0.24)], 0.07)
        pen.line([(0.5 + ex, -0.28), (0.17 + ex, -0.24)], 0.07)
    elif expr == "shocked":
        pen.arc(-0.33 + ex, -0.32, 0.14, 0.08, 200, 340, 0.05)
        pen.arc(0.33 + ex, -0.32, 0.14, 0.08, 200, 340, 0.05)
    # ---- mouth
    mx = ex * 0.8
    open_amt = 0.0
    if talking:
        open_amt = 0.5 + 0.5 * math.sin(t * 2 * math.pi * 5.5) * math.sin(t * 2 * math.pi * 1.7 + 1)
        open_amt = max(0.0, open_amt)
    if expr == "laugh":
        jitter = 0.04 * math.sin(t * 40)
        pen.chord(mx, 0.3 + jitter, 0.38, 0.30, 0, 180, INK)
        pen.chord(mx, 0.3 + jitter, 0.30, 0.10, 0, 180, WHITE)      # teeth
        for sx in (-0.42, 0.42):                                      # tears
            yy = 0.12 + (t * 1.6 % 0.5)
            pen.ellipse(sx + mx, yy, 0.06, 0.09, fill=(120, 190, 255, 255), width=0.03)
    elif expr == "shocked":
        pen.ellipse(mx, 0.35, 0.12, 0.16 + 0.05 * open_amt, fill=INK, width=0)
    elif open_amt > 0.15:
        pen.chord(mx, 0.22, 0.24, 0.10 + 0.14 * open_amt, 0, 180, INK)
    elif expr in ("happy", "smug"):
        pen.arc(mx + (0.06 if expr == "smug" else 0), 0.12, 0.26, 0.18, 20, 160, 0.07)
    elif expr in ("angry", "sad", "worried"):
        pen.arc(mx, 0.42, 0.22, 0.14, 200, 340, 0.07)
    else:
        pen.line([(mx - 0.18, 0.3), (mx + 0.18, 0.3)], 0.07)


def draw_headwear(pen: Pen, kind: str, color: tuple):
    dark = darker(color)
    if kind == "short_hair":
        pen.chord(0, 0, 1.0, 1.0, 195, 345, INK)
    elif kind == "long_hair":
        pen.chord(0, 0, 1.02, 1.02, 180, 360, (70, 45, 30, 255))
        pen.rrect(-1.08, -0.1, -0.78, 1.1, 0.15, (70, 45, 30, 255), 0.05)
        pen.rrect(0.78, -0.1, 1.08, 1.1, 0.15, (70, 45, 30, 255), 0.05)
    elif kind == "hair_bun":
        pen.chord(0, 0, 1.0, 1.0, 190, 350, INK)
        pen.ellipse(0, -1.12, 0.3, 0.26, fill=INK, width=0)
        pen.line([(-0.55, -1.12), (0.75, -1.12)], 0.05, fill=(200, 160, 40, 255))
    elif kind == "cap":
        pen.chord(0, -0.38, 0.93, 0.68, 180, 360, color)
        pen.rrect(-0.98, -0.44, 1.25, -0.3, 0.06, dark, 0.05)
        pen.ellipse(0, -1.06, 0.09, 0.06, fill=dark, width=0.04)
    elif kind == "crown":
        pts = [(-0.7, -0.65), (-0.7, -1.25), (-0.38, -0.95), (0, -1.35), (0.38, -0.95), (0.7, -1.25), (0.7, -0.65)]
        pen.poly(pts, (245, 196, 40, 255), 0.06)
        for sx in (-0.38, 0, 0.38):
            pen.ellipse(sx, -0.8, 0.07, 0.07, fill=(220, 40, 60, 255), width=0.03)
    elif kind == "helmet":
        pen.chord(0, -0.36, 1.0, 0.76, 180, 360, (150, 160, 175, 255))
        pen.rrect(-1.02, -0.46, 1.02, -0.3, 0.05, (245, 196, 40, 255), 0.05)
        pen.ellipse(0, -1.14, 0.1, 0.1, fill=(220, 50, 40, 255), width=0.04)
    elif kind == "top_hat":
        pen.rrect(-0.55, -1.75, 0.55, -0.7, 0.05, INK, 0.05)
        pen.rrect(-0.9, -0.8, 0.9, -0.65, 0.05, INK, 0.05)
        pen.rrect(-0.55, -0.95, 0.55, -0.82, 0.0, color, 0.0)
    elif kind == "hard_hat":
        pen.chord(0, -0.36, 0.98, 0.76, 180, 360, (250, 200, 30, 255))
        pen.rrect(-1.15, -0.44, 1.15, -0.3, 0.06, (230, 175, 20, 255), 0.05)
    elif kind == "pirate_hat":
        pen.poly([(-1.2, -0.55), (0, -1.45), (1.2, -0.55), (0, -0.75)], INK, 0.05)
        pen.ellipse(0, -0.98, 0.14, 0.12, fill=WHITE, width=0.03)
    elif kind == "scholar_hat":
        pen.chord(0, -0.36, 0.95, 0.7, 180, 360, color)
        pen.poly([(-1.1, -0.95), (0, -1.25), (1.1, -0.95), (0, -0.7)], INK, 0.04)
        pen.line([(0.7, -0.95), (0.85, -0.45)], 0.04, fill=(245, 196, 40, 255))
    elif kind == "chef_hat":
        pen.rrect(-0.6, -1.2, 0.6, -0.68, 0.1, WHITE, 0.06)
        for sx in (-0.45, 0, 0.45):
            pen.ellipse(sx, -1.3, 0.33, 0.3, fill=WHITE, width=0.06)
    elif kind == "bandana":
        pen.chord(0, -0.36, 0.97, 0.72, 180, 360, color)
        pen.poly([(0.85, -0.5), (1.35, -0.35), (1.2, -0.15)], color, 0.05)
    elif kind == "police_cap":
        pen.chord(0, -0.4, 1.0, 0.72, 180, 360, (30, 45, 90, 255))
        pen.rrect(-1.02, -0.48, 1.02, -0.32, 0.05, INK, 0.05)
        pen.ellipse(0, -0.75, 0.13, 0.13, fill=(245, 196, 40, 255), width=0.03)


def draw_character(char: dict, state: dict, t: float) -> Image.Image:
    """Returns an RGBA sprite; origin (head centre) is at sprite centre-top area."""
    scale = state.get("scale", 1.0)
    r = R * scale * SS
    sw, sh = int(r * 6.5), int(r * 8.5)
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ox, oy = sw / 2, r * 2.2
    pen = Pen(d, ox, oy, r)
    color = hexrgba(char.get("outfit_color"))
    action, expr = state["action"], state["expression"]
    talking = state["talking"]
    seed = state["seed"]

    # body motion
    bob = 0.04 * math.sin(t * 2 * math.pi * 0.9 + seed)
    if action in ("laugh",) or expr == "laugh":
        bob = 0.08 * abs(math.sin(t * 2 * math.pi * 3.2))
    if action == "panic":
        bob = 0.06 * math.sin(t * 2 * math.pi * 6)
    if action == "cheer":
        bob = -0.15 * abs(math.sin(t * 2 * math.pi * 1.6))
    pen.oy = oy + bob * r

    robe = bool(char.get("robe"))
    body_top, body_bot = 0.75, 2.85 if robe else 2.35
    leg_len = 0 if robe else 0.95

    # legs
    if not robe:
        swing = 0.25 * math.sin(t * 2 * math.pi * 2.2) if action == "walk" else 0.0
        for side, ph in ((-0.28, 1), (0.28, -1)):
            pen.line([(side, body_bot - 0.1), (side + swing * ph, body_bot + leg_len)], 0.09)
            pen.line([(side + swing * ph, body_bot + leg_len), (side + swing * ph + 0.22 * (1 if side > 0 else -1), body_bot + leg_len)], 0.09)

    # arms (behind body for down poses)
    sh_y = body_top + 0.45
    look = state.get("look", 0.0)
    wave = math.sin(t * 2 * math.pi * 2.5)
    arms = {
        "idle": [((-0.7, sh_y), (-0.95, sh_y + 0.9)), ((0.7, sh_y), (0.95, sh_y + 0.9))],
        "talk": [((-0.7, sh_y), (-1.15, sh_y + 0.55 + 0.15 * wave)), ((0.7, sh_y), (0.95, sh_y + 0.9))],
        "laugh": [((-0.7, sh_y), (-0.35, sh_y + 0.75)), ((0.7, sh_y), (0.35, sh_y + 0.75))],
        "point": [((-0.7, sh_y), (-0.95, sh_y + 0.9)), ((0.7, sh_y), (1.9, sh_y - 0.35))],
        "panic": [((-0.7, sh_y), (-1.3, sh_y - 1.0 + 0.2 * wave)), ((0.7, sh_y), (1.3, sh_y - 1.0 - 0.2 * wave))],
        "cheer": [((-0.7, sh_y), (-1.2, sh_y - 1.2)), ((0.7, sh_y), (1.2, sh_y - 1.2))],
        "shrug": [((-0.7, sh_y), (-1.35, sh_y - 0.1)), ((0.7, sh_y), (1.35, sh_y - 0.1))],
        "facepalm": [((-0.7, sh_y), (-0.95, sh_y + 0.9)), ((0.7, sh_y), (0.2, -0.2))],
        "walk": [((-0.7, sh_y), (-0.95 - 0.25 * wave, sh_y + 0.85)), ((0.7, sh_y), (0.95 + 0.25 * wave, sh_y + 0.85))],
    }.get(action, None) or [((-0.7, sh_y), (-0.95, sh_y + 0.9)), ((0.7, sh_y), (0.95, sh_y + 0.9))]
    if action == "point" and look < 0:
        arms[1], arms[0] = ((0.7, sh_y), (0.95, sh_y + 0.9)), ((-0.7, sh_y), (-1.9, sh_y - 0.35))

    def draw_arm(a, b):
        mid = ((a[0] + b[0]) / 2 + (0.08 if b[0] > a[0] else -0.08), (a[1] + b[1]) / 2)
        pen.line([a, mid, b], 0.09)
        pen.ellipse(b[0], b[1], 0.1, 0.1, fill=WHITE, width=0.05)

    # body
    if robe:
        pen.poly([(-0.72, body_top), (0.72, body_top), (0.95, body_bot), (-0.95, body_bot)], color, 0.07)
        pen.line([(0, body_top + 0.1), (0, body_bot - 0.05)], 0.04, fill=darker(color))
    else:
        pen.rrect(-0.78, body_top, 0.78, body_bot, 0.5, color, 0.07)
    pen.rrect(-0.78 if not robe else -0.8, body_top + 0.95, 0.78 if not robe else 0.8, body_top + 1.1, 0.03, darker(color), 0.04)
    for a, b in arms:
        draw_arm(a, b)

    # head (slight tilt via offset when laughing)
    tilt = 0.05 * math.sin(t * 2 * math.pi * 3.2) if expr == "laugh" else 0
    pen.ox = ox + tilt * r
    pen.ellipse(0, 0, 1.0, 1.0, fill=WHITE, width=0.075)
    blink = (math.fmod(t + seed, 3.7) < 0.12)
    draw_face(pen, expr, t, talking, blink, look)
    draw_headwear(pen, char.get("headwear", "none"), color)

    if action == "facepalm":
        pen.ellipse(0.2, -0.2, 0.18, 0.18, fill=WHITE, width=0.05)

    out = img.resize((sw // SS, sh // SS), Image.LANCZOS)
    return out


# ---------------------------------------------------------------- scene -------
def layout(chars_in_scene: list[dict]) -> list[float]:
    n = len(chars_in_scene)
    defaults = {1: [0.5], 2: [0.3, 0.7], 3: [0.2, 0.5, 0.8], 4: [0.14, 0.38, 0.62, 0.86]}
    xs = defaults.get(n, [0.15 + 0.7 * i / max(1, n - 1) for i in range(n)])
    return [c.get("x", xs[i]) if isinstance(c.get("x"), (int, float)) else xs[i] for i, c in enumerate(chars_in_scene)]


def render_scene(bg_path: Path, scene: dict, cast: dict, dur: float, talk_windows: list[tuple[float, float]],
                 out_mp4: Path, zoom_in: bool = True) -> None:
    """Background with slow zoom (ffmpeg) + animated character overlay (piped RGBA frames)."""
    frames = max(1, int(round(dur * FPS)))
    actors = [a for a in scene.get("characters", []) if a.get("name") in cast][:4]
    xs = layout(actors)
    scale = {1: 1.6, 2: 1.3, 3: 1.05, 4: 0.85}.get(len(actors), 0.8)
    rnd = random.Random(hash(scene.get("narration", "")) & 0xFFFF)
    states = []
    for a, x in zip(actors, xs):
        act = a.get("action") if a.get("action") in ACTIONS else "idle"
        exp = a.get("expression") if a.get("expression") in EXPRESSIONS else "neutral"
        if act == "laugh":
            exp = "laugh"
        look = -0.6 if x > 0.55 else (0.6 if x < 0.45 else 0.0)
        states.append({"name": a["name"], "x": x, "action": act, "expression": exp, "speaker": bool(a.get("speaking")),
                       "look": look, "seed": rnd.random() * 10, "scale": scale})
    if states and not any(s["speaker"] for s in states) and any(s["action"] == "talk" for s in states):
        next(s for s in states if s["action"] == "talk")["speaker"] = True

    z = "min(1.0+0.0004*on,1.12)" if zoom_in else "max(1.12-0.0004*on,1.0)"
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-loop", "1", "-framerate", str(FPS), "-i", str(bg_path),
           "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
           "-filter_complex",
           f"[0:v]scale={int(W * 1.4)}:{int(H * 1.4)},zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
           f":d={frames}:s={W}x{H}:fps={FPS}[bg];[bg][1:v]overlay=0:0:format=auto,format=yuv420p[v]",
           "-map", "[v]", "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out_mp4)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    walk_speed = 0.12  # fraction of width per second
    for f in range(frames):
        t = f / FPS
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for st in states:
            talking = st["speaker"] and any(a <= t <= b for a, b in talk_windows)
            x = st["x"]
            if st["action"] == "walk":
                x = x - walk_speed * dur / 2 + walk_speed * t
            char = cast[st["name"]]
            spr = draw_character(char, {**st, "talking": talking}, t)
            feet = (2.2 + 2.85) / 8.5 if char.get("robe") else (2.2 + 2.35 + 0.95) / 8.5
            sx = int(x * W - spr.width / 2)
            sy = int(GROUND_Y * H - spr.height * feet)  # feet on the ground line
            # soft shadow
            sh = Image.new("RGBA", (spr.width, 40), (0, 0, 0, 0))
            ImageDraw.Draw(sh).ellipse([spr.width * 0.28, 5, spr.width * 0.72, 35], fill=(0, 0, 0, 70))
            canvas.alpha_composite(sh, (sx, int(GROUND_Y * H) - 18))
            canvas.alpha_composite(spr, (sx, sy))
        proc.stdin.write(canvas.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg scene render failed")

