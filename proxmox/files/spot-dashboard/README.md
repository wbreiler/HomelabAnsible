# Proxmox dashboard for the Echo Spot

This page fits the 480 × 480 round screen on the first-generation Echo Spot
(`VN94DQ`, `rook`). It shows node availability, CPU and RAM per node,
and counts for running VMs and LXCs. It reads Proxmox every 30 seconds and
marks old readings as stale if it loses the connection.

## Preview on a Mac

Run this command from this directory. Open <http://127.0.0.1:8765/> in a
browser. The page labels the sample data.

```sh
python3 server.py --demo
```

## Connect to Proxmox

Run the dashboard on an existing LAN host with Python 3. Place the
dashboard behind an access restriction for the kiosk or use a trusted
LAN. Anyone who can reach the dashboard URL can see the summary.

1. Create a dedicated Proxmox user and an API token with privilege separation.
2. Grant both the user and token the `PVEAuditor` role at `/` with propagation.
3. Set the variables below in the service host's private environment.
4. Start the server on its LAN IP. Use the same command in the host's service manager for unattended operation.

```text
PVE_URLS=https://pve-a.example.lan:8006,https://pve-b.example.lan:8006
PVE_TOKEN=spot@pve!dashboard=TOKEN_SECRET
PVE_CA_FILE=/path/to/pve-root-ca.pem
```

Use node names or IPs that match the certificates. Use `PVE_CA_FILE` for a
private CA. The server checks the certificate and hostname. It tries the
origins in order. The token stays on the server.

```sh
python3 server.py --bind 192.0.2.10
```

Replace `192.0.2.10` with the service host's LAN IP. The start URL is
`http://<dashboard-host>:8765/`. Confirm that the page shows your node names
before you configure the Spot.

## Open at startup on the Spot

### With LineageOS and Fully Kiosk Browser

This route does not require Home Assistant. It assumes that the Spot already
runs LineageOS and has a current Android System WebView.

1. Install [Fully Kiosk Browser](https://www.fully-kiosk.com/docs/en/getting-started/installation).
2. Set **Start URL** to the dashboard URL.
3. In **Device Management**, enable **Launch on Boot**.
4. In **Toolbars and Appearance**, hide the browser and system bars.
5. Restart the Spot. Check that the dashboard opens after Wi-Fi connects.

If Wi-Fi connects after the app starts, use Fully's **Auto Reload on Page
Error** to reopen the start URL.

### With TECHO5

TECHO5 displays the page through [dashcast](https://github.com/HuskerMinion/techo5/tree/main/dashcast).
Dashcast currently requires a Home Assistant URL, a non-admin Home Assistant
token, and a dashcast key, even for a standalone web page. The dashboard
server itself does not need Home Assistant.

1. Add `DASHCAST_PAGES: Proxmox=http://<dashboard-host>:8765/` to dashcast's environment.
2. In the Spot's **Screen** settings, enter the **Dashboard server** address and key.
3. Set **Dashboard** to **Streamed**.
4. Select **Web: Proxmox** under **Dashboard to show**.
5. Turn on **Dashboard when idle**. Restart the Spot to check that the dashboard replaces the clock.

See the [TECHO5 dashboard settings](https://github.com/HuskerMinion/techo5/blob/main/docs/dashboards.md#web-pages)
for the streaming configuration.
