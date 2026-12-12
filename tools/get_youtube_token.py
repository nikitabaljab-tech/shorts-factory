"""Run ONCE on your own computer to let the pipeline upload to your channel.

1. Google Cloud Console -> new project -> enable "YouTube Data API v3".
2. OAuth consent screen: External, add your Google account as a test user,
   then press "Publish app" (otherwise the token dies after 7 days).
3. Credentials -> Create OAuth client ID -> Desktop app -> download JSON as
   client_secret.json next to this file.
4. pip install google-auth-oauthlib && python tools/get_youtube_token.py
5. Log in with the Google account that OWNS the new channel.
Copy the three printed values into GitHub -> Settings -> Secrets -> Actions.
"""
import json
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

secret = Path(__file__).with_name("client_secret.json")
flow = InstalledAppFlow.from_client_secrets_file(
    str(secret), scopes=["https://www.googleapis.com/auth/youtube",
                         "https://www.googleapis.com/auth/youtube.upload"])
creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
cfg = json.loads(secret.read_text())
cfg = cfg.get("installed") or cfg.get("web")
print("\nYT_CLIENT_ID     =", cfg["client_id"])
print("YT_CLIENT_SECRET =", cfg["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
