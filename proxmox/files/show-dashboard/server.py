"""Serve the Echo Show desk dashboard on a trusted local host."""

import argparse
import base64
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from live import PHASES, agenda, icloud_events, snapshot as live_snapshot

PAGE = Path(__file__).with_name("index.html")


def sample(now):
    today = now.date()

    def event(title, day, hour, minute=0):
        start = datetime.combine(day, time(hour, minute), now.tzinfo)
        return {"summary": title, "start": {"dateTime": start.isoformat()},
                "end": {"dateTime": (start + timedelta(hours=1)).isoformat()}}

    events = [
        event("Design review", today, 9, 30),
        event("Coffee with Sam", today, 12),
        event("Pick up a print", today, 16, 15),
        event("Morning walk", today + timedelta(days=1), 8),
    ]
    return {
        "weather": {"condition": "partlycloudy", "temperature": 58, "unit": "°F",
                    "forecast": {"date": today.isoformat(), "high": 62, "low": 43}},
        "moon": "waxing_gibbous",
        "agenda": agenda(events, now),
        "demo": True,
    }


class HomeAssistant:
    def __init__(self, origin, token, calendar, weather, moon):
        self.origin = origin
        self.token = token
        self.calendar = calendar
        self.weather = weather
        self.moon = moon

    def request(self, path, data=None):
        request = Request(
            self.origin + path,
            data=None if data is None else json.dumps(data).encode(),
            headers={"Content-Type": "application/json"},
        )
        # Do not forward this header to redirects.
        request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        with urlopen(request, timeout=6) as response:
            return json.load(response)

    def read_weather(self, now):
        state = self.request(f"/api/states/{self.weather}")
        attributes = state["attributes"]
        condition = state["state"]
        if condition in {"unknown", "unavailable"}:
            return None
        return {"condition": condition, "temperature": attributes.get("temperature"),
                "unit": attributes.get("temperature_unit") or ""}

    def read_forecast(self, now):
        data = self.request("/api/services/weather/get_forecasts?return_response",
                            {"entity_id": self.weather, "type": "daily"})
        for day in data["service_response"][self.weather]["forecast"]:
            forecast_date = datetime.fromisoformat(day["datetime"]).astimezone(now.tzinfo).date()
            if forecast_date >= now.date():
                return {"date": forecast_date.isoformat(), "high": day.get("temperature"),
                        "low": day.get("templow")}
        return None

    def read_moon(self, now):
        phase = self.request(f"/api/states/{self.moon}")["state"]
        return phase if phase in PHASES else None

    def read_agenda(self, now):
        start = datetime.combine(now.date(), time.min, now.tzinfo)
        end = start + timedelta(days=8)
        query = urlencode({"start": start.isoformat(), "end": end.isoformat()})
        return agenda(self.request(f"/api/calendars/{self.calendar}?{query}"), now)

    def snapshot(self, now):
        def read(source):
            try:
                return source(now)
            except (OSError, ValueError, KeyError, TypeError) as error:
                print(f"{source.__name__} failed: {type(error).__name__}", flush=True)
                return None

        with ThreadPoolExecutor(max_workers=4) as workers:
            weather, forecast, moon, events = workers.map(
                read, (self.read_weather, self.read_forecast, self.read_moon, self.read_agenda)
            )
        if weather is not None:
            weather["forecast"] = forecast
        return {"weather": weather, "moon": moon, "agenda": events, "demo": False}


def page_policy(page):
    def digest(tag):
        # Each standalone dashboard has one static script and one stylesheet.
        _, body = page.split(b"<" + tag + b">")
        block, _ = body.split(b"</" + tag + b">")
        return base64.b64encode(hashlib.sha256(block).digest()).decode("ascii")

    return ("default-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'none'; connect-src 'self'; "
            f"script-src 'sha256-{digest(b'script')}'; style-src 'sha256-{digest(b'style')}'")


class Dashboard(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            content = self.server.page
            content_type = "text/html; charset=utf-8"
        elif self.path == "/status":
            now = datetime.now(self.server.zone)
            snapshot = self.server.snapshot(now)
            data = {key: snapshot[key] for key in ("weather", "moon", "agenda", "demo")}
            content = json.dumps({**data, "timezone": self.server.zone.key}).encode()
            content_type = "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", self.server.policy)
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(content)

    def log_request(self, code="-", size="-"):
        # The kiosk polls all day. Report upstream errors only.
        return


def no_calendar(now):
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()

    try:
        zone = ZoneInfo(os.environ.get("SHOW_TIMEZONE", "America/Chicago"))
    except (ZoneInfoNotFoundError, ValueError):
        parser.error("Set SHOW_TIMEZONE to an IANA time zone")

    snapshot = sample
    if not args.demo and os.environ.get("SHOW_HA_URL"):
        origin = os.environ.get("SHOW_HA_URL", "").rstrip("/")
        address = urlsplit(origin)
        token = os.environ.get("SHOW_HA_TOKEN")
        if (address.scheme != "https" or not address.hostname or address.username is not None
                or address.path or address.query or address.fragment or not token):
            parser.error("Set SHOW_HA_URL to an HTTPS origin and set SHOW_HA_TOKEN")
        calendar = os.environ.get("SHOW_CALENDAR", "")
        weather = os.environ.get("SHOW_WEATHER", "")
        moon = os.environ.get("SHOW_MOON", "")
        for entity, domain in ((calendar, "calendar"), (weather, "weather"), (moon, "sensor")):
            prefix, _, name = entity.partition(".")
            if prefix != domain or not name or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in name):
                parser.error("Set SHOW_CALENDAR, SHOW_WEATHER and SHOW_MOON to their entity IDs")
        snapshot = HomeAssistant(origin, token, calendar, weather, moon).snapshot
    elif not args.demo:
        credentials = tuple(os.environ.get(name) for name in (
            "SHOW_ICLOUD_USER", "SHOW_ICLOUD_PASSWORD", "SHOW_ICLOUD_CALENDAR",
        ))
        if any(credentials) and not all(credentials):
            parser.error("Set SHOW_ICLOUD_USER, SHOW_ICLOUD_PASSWORD and SHOW_ICLOUD_CALENDAR together")
        calendar_source = no_calendar
        if all(credentials):
            username, password, calendar_name = credentials
            calendar_source = partial(icloud_events, username=username, password=password, calendar_name=calendar_name)
        snapshot = partial(live_snapshot, calendar_source=calendar_source)

    with ThreadingHTTPServer(("127.0.0.1", args.port), Dashboard) as server:
        server.page = PAGE.read_text(encoding="utf-8").encode()
        server.policy = page_policy(server.page)
        server.snapshot = snapshot
        server.zone = zone
        print(f"Dashboard listening at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
