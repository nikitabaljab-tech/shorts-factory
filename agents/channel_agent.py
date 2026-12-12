"""Agent 5 - Channel designer.

Takes an EXISTING YouTube channel and re-dresses it with our brand
(data/brand.json + brand/banner.png) through the official YouTube Data API:
  - channel description, keywords, country, default language
  - banner image
  - channel title (YouTube may refuse it via API; then it is reported)
  - a "All Stories" playlist for the shorts
What the API does NOT allow (do these by hand in YouTube Studio, 2 minutes):
  - profile picture (brand/avatar.png)
  - @handle

Needs YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN created with the
"youtube" scope (tools/get_youtube_token.py asks for it).

    python agents/channel_agent.py           # apply
    python agents/channel_agent.py --check   # only show what the channel has now
"""
from __future__ import annotations

import argparse
import os
import sys

from common import DATA, ROOT, load_json

SCOPES = ["https://www.googleapis.com/auth/youtube", "https://www.googleapis.com/auth/youtube.upload"]


def client():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    need = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    missing = [k for k in need if not os.environ.get(k)]
    if missing:
        sys.exit(f"Missing secrets: {', '.join(missing)}. Run tools/get_youtube_token.py first.")
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"],
                        scopes=SCOPES)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    yt = client()
    me = yt.channels().list(part="snippet,brandingSettings,statistics", mine=True).execute()
    if not me.get("items"):
        sys.exit("This Google account has no YouTube channel. Create one in YouTube first.")
    ch = me["items"][0]
    print(f"Channel: {ch['snippet']['title']}  id={ch['id']}  "
          f"subs={ch['statistics'].get('subscriberCount')}  videos={ch['statistics'].get('videoCount')}")
    if args.check:
        print("Description now:\n" + ch["brandingSettings"].get("channel", {}).get("description", ""))
        return

    brand = load_json(DATA / "brand.json", {})
    b, ytb = brand["channel"], brand["youtube"]
    report = []

    branding = ch.get("brandingSettings", {})
    chan = branding.get("channel", {})
    chan.update({
        "title": b["name"],
        "description": ytb["description"],
        "keywords": " ".join(f'"{k.strip()}"' if " " in k.strip() else k.strip() for k in ytb["keywords"].split(",")),
        "country": "US",
        "defaultLanguage": "en",
    })
    body = {"id": ch["id"], "brandingSettings": {"channel": chan}}

    banner = ROOT / "brand" / "banner.png"
    if banner.exists():
        try:
            up = yt.channelBanners().insert(media_body=MediaFileUpload(str(banner), mimetype="image/png")).execute()
            body["brandingSettings"]["image"] = {"bannerExternalUrl": up["url"]}
            report.append("banner uploaded")
        except HttpError as e:
            report.append(f"banner FAILED: {e.reason}")

    try:
        yt.channels().update(part="brandingSettings", body=body).execute()
        report.append(f"title, description, keywords, country set (title: {b['name']})")
    except HttpError as e:
        # title is sometimes not writable through the API - retry without it
        chan.pop("title", None)
        yt.channels().update(part="brandingSettings", body=body).execute()
        report.append(f"description, keywords, country set; title NOT changed by API ({e.reason}) - rename in Studio")

    lists = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute().get("items", [])
    name = f"{b['name']} - All Stories"
    if not any(p["snippet"]["title"] == name for p in lists):
        yt.playlists().insert(part="snippet,status", body={
            "snippet": {"title": name, "description": b["promise"], "defaultLanguage": "en"},
            "status": {"privacyStatus": "public"}}).execute()
        report.append(f"playlist '{name}' created")

    print("\n".join("  - " + r for r in report))
    print("\nDo by hand in YouTube Studio -> Customization -> Branding / Basic info:")
    print("  - Picture: brand/avatar.png")
    print(f"  - Handle: {b['handle']}")


if __name__ == "__main__":
    main()
