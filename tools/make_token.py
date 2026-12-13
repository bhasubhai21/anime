"""One-time helper: get a login token (refresh token) for a channel and for Drive.

Run it in Google Cloud Shell or on any computer:  python tools/make_token.py
It asks for your OAuth client id/secret, shows a link, you sign in (choose the right
channel!), then paste the address you were sent to. The token is printed on screen only.
Copy it into a GitHub secret. Never save it in a file or paste it in a chat.
"""
import getpass
import urllib.parse

import requests

SCOPES = ["https://www.googleapis.com/auth/youtube", "https://www.googleapis.com/auth/drive.file"]
REDIRECT = "http://localhost"

client_id = input("OAuth client id: ").strip()
client_secret = getpass.getpass("OAuth client secret (hidden): ").strip()
params = {"client_id": client_id, "redirect_uri": REDIRECT, "response_type": "code", "access_type": "offline",
          "prompt": "consent", "scope": " ".join(SCOPES)}
print("\nOpen this link, sign in, choose the CHANNEL you want, and allow access:\n")
print("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params))
print("\nThe page that opens afterwards will fail to load (that is normal).")
pasted = input("Copy the whole address from the browser bar and paste it here: ").strip()
code = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query).get("code", [pasted])[0]
r = requests.post("https://oauth2.googleapis.com/token", data={
    "code": code, "client_id": client_id, "client_secret": client_secret,
    "redirect_uri": REDIRECT, "grant_type": "authorization_code"}, timeout=30)
data = r.json()
if "refresh_token" not in data:
    raise SystemExit("No refresh token received. Error: " + str(data.get("error", "unknown")))
print("\nREFRESH TOKEN (copy it now, it is not saved anywhere):\n")
print(data["refresh_token"])
