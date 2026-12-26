import base64
import hashlib
import json
import re
import unittest
from datetime import datetime
from functools import partial
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from live import icloud_events, snapshot
from server import Dashboard, PAGE, page_policy, HomeAssistant, agenda


class DashboardTests(unittest.TestCase):
    def test_calendar_failure_does_not_expose_credentials_or_hide_other_sources(self):
        calendar = partial(Mock(side_effect=ValueError("private-url")), "private-token")
        with patch("live.weather", return_value="sun"), patch("live.moon", return_value="full"), \
                patch("builtins.print") as log:
            result = snapshot(datetime.now(ZoneInfo("UTC")), calendar)
        self.assertEqual(result, dict(weather="sun", moon="full", agenda=None, demo=False))
        log.assert_called_once_with("calendar failed: ValueError", flush=True)

    def test_page_policy_matches_bundled_code(self):
        page = PAGE.read_text(encoding="utf-8").encode()
        policy = page_policy(page)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("connect-src 'self'", policy)
        self.assertNotIn("unsafe-", policy)
        for tag in ("script", "style"):
            block, = re.findall(f"<{tag}>(.*?)</{tag}>".encode(), page, re.S)
            digest = base64.b64encode(hashlib.sha256(block).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", policy)

    def test_status_only_returns_display_fields(self):
        data = dict(weather=None, moon=None, agenda=None, demo=False)
        handler = Mock(path="/status")
        handler.server.zone = ZoneInfo("UTC")
        handler.server.snapshot.return_value = {**data, "token": "private"}
        Dashboard.do_GET(handler)
        self.assertEqual(json.loads(handler.wfile.write.call_args.args[0]), {**data, "timezone": "UTC"})

    @unittest.skipUnless(find_spec("caldav"), "requires python3-caldav")
    def test_icloud_reads_the_selected_calendar_and_formats_events(self):
        from icalendar import Calendar

        now = datetime(2026, 7, 8, 10, tzinfo=ZoneInfo("America/Chicago"))
        payload = Calendar.from_ical(
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
            "BEGIN:VEVENT\r\nUID:day\r\nDTSTART;VALUE=DATE:20260708\r\n"
            "SUMMARY:All day\r\nDESCRIPTION:Private details\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:timed\r\nDTSTART:20260709T123000Z\r\n"
            "DURATION:PT1H\r\nSUMMARY:Next\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:cancelled\r\nDTSTART:20260708T140000Z\r\n"
            "STATUS:CANCELLED\r\nSUMMARY:Cancelled\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        with patch("caldav.DAVClient") as factory:
            client = factory.return_value.__enter__.return_value
            other, selected = Mock(), Mock()
            client.principal.return_value.calendars.return_value = [other, selected]
            other.get_display_name.return_value = "Other"
            selected.get_display_name.return_value = "Personal"
            selected.search.return_value = [SimpleNamespace(icalendar_instance=payload)]

            result = icloud_events(now, "test@example.com", "example", "Personal")

        other.search.assert_not_called()
        self.assertTrue(selected.search.call_args.kwargs["expand"])
        self.assertEqual([event["title"] for event in result["today"]], ["All day"])
        self.assertTrue(result["today"][0]["all_day"])
        self.assertEqual(result["next"]["start"], "2026-07-09T07:30:00-05:00")
        self.assertNotIn("Private details", repr(result))

    def test_agenda_handles_exclusive_all_day_end_and_local_midnight(self):
        now = datetime(2026, 7, 8, 10, tzinfo=ZoneInfo("America/Chicago"))
        events = [
            {"summary": "Ended yesterday", "start": {"date": "2026-07-07"},
             "end": {"date": "2026-07-08"}},
            {"summary": "On today", "start": {"date": "2026-07-07"},
             "end": {"date": "2026-07-09"}},
            {"summary": "Late today", "start": {"dateTime": "2026-07-09T03:00:00Z"},
             "end": {"dateTime": "2026-07-09T04:00:00Z"}},
            {"summary": "Early tomorrow", "start": {"dateTime": "2026-07-09T12:00:00Z"},
             "end": {"dateTime": "2026-07-09T13:00:00Z"}},
        ]

        result = agenda(events, now)

        self.assertEqual([event["title"] for event in result["today"]], ["On today", "Late today"])
        self.assertTrue(result["today"][0]["all_day"])
        self.assertEqual(result["today"][1]["start"], "2026-07-08T22:00:00-05:00")
        self.assertEqual(result["next"]["title"], "Early tomorrow")

    def test_snapshot_reduces_home_assistant_payload_and_isolates_failure(self):
        source = HomeAssistant("https://assistant.example", "test-token", "calendar.icloud",
                               "weather.home", "sensor.moon_phase")
        now = datetime(2026, 7, 8, 10, tzinfo=ZoneInfo("America/Chicago"))

        def request(path, data=None):
            if path == "/api/states/weather.home":
                return {"state": "sunny", "attributes": {"temperature": 74, "temperature_unit": "°F"}}
            if path == "/api/services/weather/get_forecasts?return_response":
                self.assertEqual(data, {"entity_id": "weather.home", "type": "daily"})
                return {"service_response": {"weather.home": {"forecast": [
                    {"datetime": "2026-07-08T12:00:00Z", "temperature": 79, "templow": 64},
                ]}}}
            if path.startswith("/api/calendars/calendar.icloud?"):
                self.assertIn("start=2026-07-08T00%3A00%3A00-05%3A00", path)
                return [{"summary": "Appointment", "description": "Private details",
                         "start": {"date": "2026-07-08"}, "end": {"date": "2026-07-09"}}]
            raise OSError("Moon unavailable")

        with patch.object(source, "request", side_effect=request), patch("builtins.print"):
            result = source.snapshot(now)

        self.assertEqual(result["weather"]["forecast"], {"date": "2026-07-08", "high": 79, "low": 64})
        self.assertEqual(result["agenda"]["today"][0]["title"], "Appointment")
        self.assertNotIn("Private details", repr(result))
        self.assertIsNone(result["moon"])


if __name__ == "__main__":
    unittest.main()
