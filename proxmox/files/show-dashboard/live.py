"""Read Gallatin weather, the moon phase, and iCloud events for the LXC."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from urllib.parse import urlencode
from urllib.request import urlopen

COORDS = {"latitude": 36.3885, "longitude": -86.4467}
CONDITIONS = {
    1: "partlycloudy", 2: "partlycloudy", 3: "cloudy", 45: "fog", 48: "fog",
    51: "rainy", 53: "rainy", 55: "rainy", 56: "snowy-rainy", 57: "snowy-rainy",
    61: "rainy", 63: "rainy", 65: "pouring", 66: "snowy-rainy", 67: "snowy-rainy",
    71: "snowy", 73: "snowy", 75: "snowy", 77: "snowy", 80: "rainy", 81: "rainy",
    82: "pouring", 85: "snowy", 86: "snowy", 95: "lightning-rainy",
    96: "lightning-rainy", 99: "lightning-rainy",
}


PHASES = (
    "new_moon", "waxing_crescent", "first_quarter", "waxing_gibbous",
    "full_moon", "waning_gibbous", "last_quarter", "waning_crescent",
)


def agenda(events, now):
    today = now.date()
    midnight = datetime.combine(today, time.min, now.tzinfo)
    today_events = []
    next_event = None

    def local_time(value):
        if "date" in value:
            return datetime.combine(date.fromisoformat(value["date"]), time.min, now.tzinfo)
        return datetime.fromisoformat(value["dateTime"]).astimezone(now.tzinfo)

    for event in sorted(events, key=lambda item: local_time(item["start"])):
        start = local_time(event["start"])
        end = local_time(event["end"])
        if start < midnight and end <= midnight:
            continue
        all_day = "date" in event["start"]
        item = {
            "title": event.get("summary") or "Untitled event",
            "start": start.isoformat(),
            "all_day": all_day,
            "continues": start.date() < today,
        }
        if start.date() <= today:
            today_events.append(item)
        else:
            next_event = item
            break
    return {"today": today_events, "next": next_event}


def get(url, params):
    with urlopen(url + "?" + urlencode(params), timeout=6) as response:
        return json.load(response)


@lru_cache(maxsize=2)
def weather(slot, timezone):
    data = get("https://api.open-meteo.com/v1/forecast", {
        **COORDS, "current": "temperature_2m,weather_code,is_day",
        "daily": "temperature_2m_max,temperature_2m_min",
        "temperature_unit": "fahrenheit", "timezone": timezone, "forecast_days": 1,
    })
    current, daily = data["current"], data["daily"]
    clear = "sunny" if current["is_day"] else "clear-night"
    code = current["weather_code"]
    return {"location": "Gallatin", "condition": clear if code == 0 else CONDITIONS.get(code, "exceptional"),
            "temperature": current["temperature_2m"], "unit": "°F",
            "forecast": {"date": daily["time"][0], "high": daily["temperature_2m_max"][0],
                         "low": daily["temperature_2m_min"][0]}}


@lru_cache(maxsize=2)
def moon(day, offset):
    data = get("https://aa.usno.navy.mil/api/rstt/oneday", {
        "date": day, "coords": f"{COORDS['latitude']},{COORDS['longitude']}", "tz": offset,
    })
    phase = data["properties"]["data"]["curphase"].lower().replace(" ", "_")
    return phase if phase in PHASES else None


def event_fields(event, timezone):
    start = event.decoded("DTSTART")
    default_duration = timedelta(days=1) if type(start) is date else timedelta()
    end = event.decoded("DTEND") if "DTEND" in event else start + event.decoded("DURATION", default_duration)

    def encode(value):
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone)
            return {"dateTime": value.isoformat()}
        return {"date": value.isoformat()}

    return {"summary": str(event.get("SUMMARY", "")), "start": encode(start), "end": encode(end)}


def icloud_events(now, username, password, calendar_name):
    from caldav import DAVClient

    start = datetime.combine(now.date(), time.min, now.tzinfo)
    end = start + timedelta(days=8)
    with DAVClient(url="https://caldav.icloud.com/", username=username, password=password, timeout=8) as client:
        calendars = [item for item in client.principal().calendars() if item.get_display_name() == calendar_name]
        if len(calendars) != 1:
            raise ValueError("Expected one iCloud calendar with the configured name")
        results = calendars[0].search(start=start, end=end, event=True, expand=True)
        events = [
            event_fields(event, now.tzinfo)
            for result in results
            for event in result.icalendar_instance.walk("VEVENT")
            if event.get("STATUS") != "CANCELLED"
        ]
    return agenda(events, now)


def snapshot(now, calendar_source):
    def read(label, call, *args):
        try:
            return call(*args)
        except Exception as error:
            # The calendar library can raise provider-specific errors containing private URLs.
            print(f"{label} failed: {type(error).__name__}", flush=True)
            return None

    with ThreadPoolExecutor(max_workers=3) as worker:
        forecast = worker.submit(read, "weather", weather, int(now.timestamp()) // 600, now.tzinfo.key)
        phase = worker.submit(read, "moon", moon, now.date(), now.utcoffset() / timedelta(hours=1))
        events = worker.submit(read, "calendar", calendar_source, now)
        return {"weather": forecast.result(), "moon": phase.result(), "agenda": events.result(), "demo": False}
