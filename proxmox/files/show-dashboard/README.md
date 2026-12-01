# Echo Show desk dashboard

The landscape display shows the clock, moon phase, weather, and your iCloud
agenda. It shows up to three events today and the first event in the next seven
days. The page refreshes once a minute. The Spot has its own dashboard.

## Preview on a Mac

From the repository root, start the sample dashboard.

```sh
python3 proxmox/files/show-dashboard/server.py --demo
```

Open <http://127.0.0.1:8766/>. The preview uses sample events and requires no
credentials. Set `SHOW_TIMEZONE` to change the preview time zone.

## Connect live data

This version uses an existing Home Assistant instance. Add
[CalDAV](https://www.home-assistant.io/integrations/caldav/) with
`https://caldav.icloud.com/`, your Apple Account address, and an
[Apple app-specific password](https://support.apple.com/en-us/102654). Select
the calendar you want to show. Add the
[Moon](https://www.home-assistant.io/integrations/moon/) integration and select
a [weather integration](https://www.home-assistant.io/integrations/weather/)
with a daily forecast.

On a host with Python 3.11 or newer, set these environment variables in the
service configuration. Store the token in a protected local file or your
secret store. Use a dedicated non-admin Home Assistant account for the token.

| Variable | Example |
| --- | --- |
| `SHOW_HA_URL` | `https://assistant.example.net` |
| `SHOW_HA_TOKEN` | Long-lived Home Assistant access token |
| `SHOW_CALENDAR` | `calendar.personal` |
| `SHOW_WEATHER` | `weather.home` |
| `SHOW_MOON` | `sensor.moon_phase` |
| `SHOW_TIMEZONE` | `America/Chicago` |

Run `python3 proxmox/files/show-dashboard/server.py` without `--demo`. The
server listens on loopback port 8766. Use a private HTTPS reverse proxy with
authentication to give the Show access. The proxy upstream is
`http://127.0.0.1:8766` on the dashboard host. Titles and times go to the
browser. Calendar descriptions, locations, and credentials stay on the server.

## Display on the Show

1. Install Fully Kiosk Browser after LineageOS boots.
2. Set **Start URL** to the private dashboard URL.
3. Enable **Launch on Boot** and hide the system and browser bars.
4. Restart the Show and verify the agenda after Wi-Fi connects.

## Tests

From the repository root, run:

```sh
python3 -B -m unittest discover -s proxmox/files/show-dashboard
```
