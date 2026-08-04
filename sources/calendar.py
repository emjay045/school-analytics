import json
import datetime
from pathlib import Path

try:
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import Flow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    HAS_GOOGLE = True
except ImportError:
    HAS_GOOGLE = False

SCOPES = ["https://www.googleapis.com/auth/calendar"]
TOKEN_PATH = Path(__file__).parent.parent / "token.json"
SECRET_PATH = Path(__file__).parent.parent / "client_secret.json"

# google calendar access. token.json and client_secret.json live outside the repo (gitignored),
# so if you clone this it'll just tell you they're missing and quit.

class CalendarReader:
    def __init__(self):
        self.service = None
        if not HAS_GOOGLE:
            print("Install: pip install google-api-python-client google-auth-oauthlib")
            return
        creds = None
        if TOKEN_PATH.exists():
            creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not SECRET_PATH.exists():
                    print(f"Missing {SECRET_PATH}")
                    return
                # first run has no token, so spin up a local server and do the OAuth dance
                creds = self._auth_manual()
            if creds:
                TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        if creds:
            self.service = build("calendar", "v3", credentials=creds)

    def _auth_manual(self):
        from http.server import HTTPServer, BaseHTTPRequestHandler
        import urllib.parse
        import webbrowser
        import threading

        # darting a local listener on 42813. google redirects to it after you authorize.
        client_config = json.loads(SECRET_PATH.read_text(encoding="utf-8"))
        flow = Flow.from_client_config(client_config, SCOPES)
        flow.redirect_uri = "http://127.0.0.1:42813/callback"

        auth_url, _ = flow.authorization_url(prompt="consent", access_type="offline")

        auth_code = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(parsed.query)
                code = params.get("code", [None])[0]
                if code:
                    auth_code.append(code)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<html><body><h1>Authorized!</h1><p>You can close this tab.</p></body></html>")
                else:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b"No code received")
                threading.Thread(target=self.server.shutdown).start()

            def log_message(self, fmt, *args):
                pass

        server = None
        try:
            server = HTTPServer(("127.0.0.1", 42813), Handler)
        except OSError:
            print("Port 42813 is already in use. Close whatever's holding it and retry.")
            return None
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        webbrowser.open(auth_url)
        print("Browser opened. Authorize the app, then return here.")
        t.join(timeout=120)
        server.server_close()
        if auth_code:
            flow.fetch_token(code=auth_code[0])
            return flow.credentials
        print("No authorization received. Timed out.")
        return None

    def get_events(self, days=14):
        # just the primary calendar, next N days, sorted how google hands them to us
        if not self.service:
            return []
        now = datetime.datetime.now(datetime.timezone.utc).isoformat() + "Z"
        end = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days)).isoformat() + "Z"
        events_result = self.service.events().list(
            calendarId="primary", timeMin=now, timeMax=end,
            singleEvents=True, orderBy="startTime"
        ).execute()
        events = events_result.get("items", [])
        result = []
        for e in events:
            start = e["start"].get("dateTime", e["start"].get("date", ""))
            result.append({
                "summary": e.get("summary", ""),
                "start": start,
                "end": e["end"].get("dateTime", e["end"].get("date", "")),
                "description": e.get("description", ""),
            })
        return result

    def get_all_events(self, days=30):
        # everything across every calendar i have, not just primary.
        # some calendars are read-only and throw, which is why there's a naked try/except down there.
        if not self.service:
            return []
        cals = self.service.calendarList().list().execute()
        all_events = []
        now = datetime.datetime.now(datetime.timezone.utc).isoformat() + "Z"
        end = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days)).isoformat() + "Z"
        for cal_entry in cals.get("items", []):
            try:
                events = self.service.events().list(
                    calendarId=cal_entry["id"], timeMin=now, timeMax=end,
                    singleEvents=True, orderBy="startTime"
                ).execute()
                for e in events.get("items", []):
                    start = e["start"].get("dateTime", e["start"].get("date", ""))
                    all_events.append({
                        "summary": e.get("summary", ""),
                        "start": start,
                        "end": e["end"].get("dateTime", e["end"].get("date", "")),
                        "calendar": cal_entry["summary"],
                        "description": e.get("description", ""),
                    })
            except:
                pass
        all_events.sort(key=lambda x: x["start"])
        return all_events

    def create_event(self, summary, start_dt, end_dt, calendar="primary", description="", timezone="America/Denver"):
        if not self.service:
            return None
        event = {
            "summary": summary,
            "description": description,
            "start": {"dateTime": start_dt, "timeZone": timezone},
            "end": {"dateTime": end_dt, "timeZone": timezone},
        }
        created = self.service.events().insert(calendarId=calendar, body=event).execute()
        return created.get("id")
