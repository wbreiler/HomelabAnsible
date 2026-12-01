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

## Install on a Debian 13 LXC

Use an existing Terraform-managed guest. Add the guest to the
`show_dashboard_guests` inventory group and set `terraform_guest_name` to its
hostname. From `proxmox/`, run:

```sh
ansible-playbook show-dashboard-guests.yml --limit <guest>
```

The service starts with live Gallatin weather and moon data. It uses Open-Meteo
and the U.S. Naval Observatory. The calendar appears after you configure iCloud.

Create a dedicated [Apple app-specific password](https://support.apple.com/en-us/102654).
Put the following values in `/etc/show-dashboard.env` on the guest. Give root
ownership of the file and set its mode to `0600`. Enter the values in a local
editor so the password stays out of shell history.

```ini
SHOW_ICLOUD_USER="your Apple Account address"
SHOW_ICLOUD_PASSWORD="your app-specific password"
SHOW_ICLOUD_CALENDAR="the exact iCloud calendar name"
```

Restart `show-dashboard.service`. The service reads the selected calendar
directly from iCloud. It sends event titles and times to the browser. Calendar
descriptions, locations, and credentials stay out of the dashboard response.

Keep the service on loopback port 8766. Put an authenticated HTTPS reverse
proxy on the same guest to give the Show access. Set the proxy upstream to
`http://127.0.0.1:8766`.

### Existing Home Assistant installations

The Home Assistant configuration remains available. Set `SHOW_HA_URL` to its
HTTPS origin and `SHOW_HA_TOKEN` to a dedicated non-admin token. Set
`SHOW_CALENDAR`, `SHOW_WEATHER`, and `SHOW_MOON` to the entity IDs.
Configure the weather entity for Gallatin and include a daily forecast.
Set `SHOW_TIMEZONE` if the dashboard uses a time zone other than
`America/Chicago`.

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
