"""Agent 1 - Brand designer.

Creates the channel identity (name, handle, descriptions, bios, colours) and
renders the artwork: avatar, YouTube banner, TikTok avatar.

    python agents/brand_agent.py            # render artwork from data/brand.json
    python agents/brand_agent.py --rebrand  # ask Claude for a fresh identity first

Accounts must be registered by a human (phone verification). This agent gives
you everything to paste in: see brand/BRAND_KIT.md.
"""
from __future__ import annotations

import argparse
import json

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from common import ASSETS, DATA, ROOT, ask_claude_json, load_json, save_json

OUTDIR = ROOT / "brand"
ANTON = str(ASSETS / "fonts" / "Anton-Regular.ttf")
INTER = str(ASSETS / "fonts" / "Inter.ttf")


def hexrgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def fit_font(draw, text, path, max_w, start):
    size = start
    while size > 10:
        f = ImageFont.truetype(path, size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 4
    return ImageFont.truetype(path, size)


def glow_bg(w, h, c):
    bg = Image.new("RGB", (w, h), hexrgb(c["bg"]))
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    d = ImageDraw.Draw(glow)
    r = int(min(w, h) * 0.55)
    d.ellipse([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r], fill=tuple(int(x * 0.35) for x in hexrgb(c["accent"])))
    glow = glow.filter(ImageFilter.GaussianBlur(min(w, h) // 5))
    return ImageChops.add(bg, glow)


def avatar(brand: dict, size: int = 800) -> Image.Image:
    c = brand["channel"]["colors"]
    img = glow_bg(size, size, c)
    d = ImageDraw.Draw(img)
    words = brand["channel"]["name"].upper().split()
    lines = [" ".join(words[:-1]), words[-1]] if len(words) > 2 else words
    # speech-bubble shape behind the text
    pad = size * 0.12
    d.rounded_rectangle([pad, pad * 1.3, size - pad, size - pad * 1.6], radius=int(size * 0.09), fill=hexrgb(c["accent"]))
    d.polygon([(size * 0.30, size - pad * 1.65), (size * 0.22, size - pad * 0.75), (size * 0.44, size - pad * 1.65)],
              fill=hexrgb(c["accent"]))
    box_w = size - 2 * pad - size * 0.1
    fonts = [fit_font(d, ln, ANTON, box_w, int(size * 0.3)) for ln in lines]
    heights = [f.getbbox(ln)[3] for f, ln in zip(fonts, lines)]
    total = sum(heights) + (len(lines) - 1) * size * 0.02
    y = (pad * 1.3 + size - pad * 1.6) / 2 - total / 2
    for ln, f, hgt in zip(lines, fonts, heights):
        d.text((size / 2, y), ln, font=f, fill=hexrgb(c["bg"]), anchor="mt")
        y += hgt + size * 0.02
    return img


def banner(brand: dict) -> Image.Image:
    c = brand["channel"]["colors"]
    W, H = 2560, 1440
    img = glow_bg(W, H, c)
    d = ImageDraw.Draw(img)
    # YouTube safe area for all devices: 1546 x 423 centred
    name = brand["channel"]["name"].upper()
    f = fit_font(d, name, ANTON, 1400, 230)
    d.text((W / 2, H / 2 - 60), name, font=f, fill=hexrgb(c["text"]), anchor="mm")
    tag = brand["channel"]["tagline"]
    ft = ImageFont.truetype(INTER, 62)
    try:
        ft.set_variation_by_axes([14, 700])
    except Exception:
        pass
    tw = d.textlength(tag, font=ft)
    d.rounded_rectangle([W / 2 - tw / 2 - 40, H / 2 + 70, W / 2 + tw / 2 + 40, H / 2 + 170], radius=50, fill=hexrgb(c["accent"]))
    d.text((W / 2, H / 2 + 120), tag, font=ft, fill=hexrgb(c["bg"]), anchor="mm")
    fs = ImageFont.truetype(INTER, 40)
    d.text((W / 2, H / 2 + 215), "NEW TRUE STORY EVERY DAY", font=fs, fill=hexrgb(c["text"]), anchor="mm")
    return img


BRAND_SCHEMA = {
    "type": "object",
    "properties": {"brand_json": {"type": "string", "description": "full brand.json as a JSON string, same keys"}},
    "required": ["brand_json"],
    "additionalProperties": False,
}


def rebrand() -> None:
    cur = load_json(DATA / "brand.json", {})
    guide = load_json(DATA / "style_guide.json", {})
    res = ask_claude_json(
        "You are a YouTube/TikTok brand designer for faceless storytelling channels.",
        f"Current brand:\n{json.dumps(cur, ensure_ascii=False)}\n\nContent style:\n{json.dumps(guide, ensure_ascii=False)}\n\n"
        "Create a fresh, memorable English brand for this channel (name <= 3 words, available-looking handle, "
        "tagline, descriptions, bios, 4 colours as hex). Keep the same JSON keys.",
        BRAND_SCHEMA)
    save_json(DATA / "brand.json", json.loads(res["brand_json"]))


def write_kit(brand: dict) -> None:
    ch, yt, tt = brand["channel"], brand["youtube"], brand["tiktok"]
    md = f"""# Бренд-кит канала: {ch['name']}

Файлы: `avatar.png` (800x800), `banner.png` (2560x1440), `tiktok_avatar.png` (400x400).

## YouTube
- **Название:** {ch['name']}
- **Псевдоним (handle):** {ch['handle']}
- **Описание:**

```
{yt['description']}
```
- **Ключевые слова:** {yt['keywords']}
- Фото профиля: `avatar.png`; баннер: `banner.png`

## TikTok
- **Имя:** {ch['name']}
- **Username:** {ch['tiktok_username']}
- **Bio:**

```
{tt['bio']}
```
- Фото профиля: `tiktok_avatar.png`

## Запасные названия
{', '.join(brand.get('name_alternatives', []))}

## Закреплённый комментарий под каждым роликом
{brand.get('first_pinned_comment', '')}
"""
    (OUTDIR / "BRAND_KIT.md").write_text(md, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebrand", action="store_true")
    args = ap.parse_args()
    if args.rebrand:
        rebrand()
    brand = load_json(DATA / "brand.json", {})
    OUTDIR.mkdir(exist_ok=True)
    a = avatar(brand)
    a.save(OUTDIR / "avatar.png")
    a.resize((400, 400), Image.LANCZOS).save(OUTDIR / "tiktok_avatar.png")
    banner(brand).save(OUTDIR / "banner.png")
    write_kit(brand)
    print(f"Brand kit written to {OUTDIR}")


if __name__ == "__main__":
    main()
