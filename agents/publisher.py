"""Publisher - sends a finished video wherever credentials exist.

YouTube : YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN  (tools/get_youtube_token.py)
          YT_PRIVACY = public | unlisted | private   (default public)
TikTok  : TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, TIKTOK_REFRESH_TOKEN
          Uploads to the TikTok app inbox as a draft: you get a notification
          and tap "Post". (Direct public posting needs TikTok's app audit.)
Telegram: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID - sends you the file + caption,
          handy as a backup and for manual TikTok/Instagram posting.
Every channel is optional; missing credentials = skipped.
"""
from __future__ import annotations

import os
from pathlib import Path

import requests


def _caption(script: dict) -> str:
    tags = " ".join(h if h.startswith("#") else f"#{h}" for h in script["hashtags"])
    return f"{script['description']}\n\n{tags}"


def youtube(video: Path, script: dict) -> str | None:
    need = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    if not all(os.environ.get(k) for k in need):
        print("  youtube: no credentials, skipped")
        return None
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    body = {
        "snippet": {
            "title": script["title"][:100],
            "description": _caption(script)[:4900],
            "tags": script["tags"][:15],
            "categoryId": "27",  # Education
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": (os.environ.get("YT_PRIVACY") or "public"),
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,
        },
    }
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), mimetype="video/mp4", resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    url = f"https://youtube.com/shorts/{resp['id']}"
    print(f"  youtube: {url}")
    return url


def tiktok(video: Path, script: dict) -> str | None:
    need = ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN")
    if not all(os.environ.get(k) for k in need):
        print("  tiktok: no credentials, skipped")
        return None
    tok = requests.post("https://open.tiktokapis.com/v2/oauth/token/", data={
        "client_key": os.environ["TIKTOK_CLIENT_KEY"],
        "client_secret": os.environ["TIKTOK_CLIENT_SECRET"],
        "grant_type": "refresh_token",
        "refresh_token": os.environ["TIKTOK_REFRESH_TOKEN"],
    }, timeout=30).json()
    if "access_token" not in tok:
        print(f"  tiktok: token refresh failed: {tok}")
        return None
    if tok.get("refresh_token") and tok["refresh_token"] != os.environ["TIKTOK_REFRESH_TOKEN"]:
        print("  tiktok: WARNING refresh token rotated - update the TIKTOK_REFRESH_TOKEN secret")
    size = video.stat().st_size
    init = requests.post(
        "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/",
        headers={"Authorization": f"Bearer {tok['access_token']}", "Content-Type": "application/json; charset=UTF-8"},
        json={"source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}},
        timeout=30,
    ).json()
    if init.get("error", {}).get("code") not in (None, "ok"):
        print(f"  tiktok: init failed: {init['error']}")
        return None
    up = requests.put(init["data"]["upload_url"], data=video.read_bytes(), timeout=300, headers={
        "Content-Type": "video/mp4", "Content-Range": f"bytes 0-{size - 1}/{size}"})
    up.raise_for_status()
    print("  tiktok: sent to inbox as draft")
    return f"tiktok-inbox:{init['data']['publish_id']}"


def telegram(video: Path, script: dict, links: list[str]) -> None:
    if not (os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")):
        print("  telegram: no credentials, skipped")
        return
    text = f"🎬 {script['title']}  [{script['agent']}]\n\n{_caption(script)}\n\n" + "\n".join(links)
    with video.open("rb") as f:
        r = requests.post(
            f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendVideo",
            data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "caption": text[:1024], "supports_streaming": "true"},
            files={"video": (video.name, f, "video/mp4")}, timeout=300)
    print(f"  telegram: {'sent' if r.ok else r.text[:200]}")


def publish_all(video: Path, script: dict) -> dict:
    links = {}
    for name, fn in (("youtube", youtube), ("tiktok", tiktok)):
        try:
            if url := fn(video, script):
                links[name] = url
        except Exception as e:  # one platform failing must not stop the others
            print(f"  {name}: FAILED {type(e).__name__}: {e}")
    try:
        telegram(video, script, list(links.values()))
    except Exception as e:
        print(f"  telegram: FAILED {e}")
    return links
