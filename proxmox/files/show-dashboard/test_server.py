import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from server import HomeAssistant, agenda


class DashboardTests(unittest.TestCase):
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
