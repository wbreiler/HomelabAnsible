# Homelab dashboard for the Echo Spot

This page fits the 480 × 480 round screen on the first-generation Echo Spot
(`VN94DQ`, `rook`). It rotates through Proxmox VE, Proxmox Backup Server,
TrueNAS, and GPU usage, in that order, every 10 seconds. Tap the next service name
to advance now.
PVE, PBS, and TrueNAS refresh every 30 seconds. GPU usage refreshes every
10 seconds. Each view marks old readings as stale if its connection fails.

- **PVE** shows node availability, CPU and RAM, and running VM and LXC counts.
  It names a single offline node in the status line and lists offline nodes
  before reachable nodes.
- **PBS** shows datastore availability and capacity in use. A selected datastore can show its active backup count.
- **TrueNAS** shows pool health and capacity in use.
- **GPU usage** shows NVIDIA GPU load, video encode and decode load, and VRAM use.

## Preview on a Mac

Run this command from this directory. Open <http://127.0.0.1:8765/> in a
browser. The page labels the sample data.

```sh
python3 server.py --demo
```

## Connect to Proxmox VE

### Host the dashboard in an LXC

Use the [Terraform guest workflow](../../../terraform/README.md#create-a-guest-and-install-its-application)
with a Debian LXC profile and `"app": "spot_dashboard"`. The workflow
configures the existing guest with `proxmox/spot-dashboard-guests.yml`. The
systemd service starts at guest boot and serves port 8765 on the LAN.

In the private application variables, use `spot_dashboard_demo: true` for
sample data. For live PVE and PBS data, use `spot_dashboard_environment` for
the variables below. Use `spot_dashboard_ca_bundle` for any private CA
certificates and point the CA variables to `/opt/spot-dashboard/trust.pem`.
If the guest cannot resolve the hostname in the PBS certificate, set
`spot_dashboard_pbs_host_entry` to the address and that hostname.
For dedicated TrueNAS and GPU access, use the [TrueNAS monitoring account
playbook](../../../truenas/README.md#echo-spot-monitoring-account).

### Configure the read-only API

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

## Add Proxmox Backup Server and TrueNAS

If a source has no configuration, its screen shows **Setup needed**.

For PBS, grant `DatastoreAudit` on each monitored `/datastore/<name>` to both
the PBS user and token. Set these private environment variables. The PBS
token format uses a colon between the token ID and secret.

```text
PBS_URL=https://pbs.example.lan:8007
PBS_TOKEN=spot@pbs!dashboard:TOKEN_SECRET
PBS_CA_FILE=/path/to/pbs-ca.pem
PBS_DATASTORE=example-store
```

Set `PBS_CA_FILE` if the system trust store does not trust the PBS certificate.
Set `PBS_DATASTORE` to display a single datastore and its running backup
count. Leave it unset to display all visible datastores. The count requires
effective `Sys.Audit` at `/system/tasks` for the PBS token. An `Audit` ACL
on that path with propagation disabled is sufficient when the token's user
already has that privilege. The dashboard requests only running backup tasks
for the selected datastore. It does not check backup age or restore readiness.

For TrueNAS, set `TRUENAS_SSH` to an SSH host alias on the dashboard server.
Configure the alias with the correct account and port. Use an already
authorized connection and a verified host key. The dashboard server runs
only `midclt call pool.query` over this connection. The Spot never receives
SSH credentials. The service account must be able to connect without a
prompt. Restart the dashboard server after you add the configuration.

## Add GPU usage

Set `GPU_SSH` to an SSH host alias for the machine where `nvidia-smi` can see
the NVIDIA GPU. Use the same alias as `TRUENAS_SSH` if the GPU is in TrueNAS
and the service account can run `nvidia-smi` there. Restart the dashboard server.

The collector reads one hardware sample per request. The encode and decode
readings show combined activity from Plex, Tdarr, and any other processes on
that GPU. The view cannot identify which app produced the load. An em dash
means the driver did not provide that metric. A zero means the driver
reported no load for that sample.

### Dedicated SSH access from the LXC

Set `spot_dashboard_nas_ssh` in the protected guest variables. Set its
`host` and `port` to the TrueNAS SSH endpoint. Set `host_key` to the
Ed25519 host public key obtained through a trusted connection. Apply the
guest playbook to generate `nas-pool.pub` and `nas-gpu.pub` under
`/etc/spot-dashboard-ssh` in the guest.

Pass those public keys to the TrueNAS access playbook. Then set
`TRUENAS_SSH=nas-pool` and `GPU_SSH=nas-gpu` in the private dashboard
environment and reapply the guest playbook. The private keys stay inside the
LXC. Systemd supplies them to the dashboard service as credentials.

## Open at startup on the Spot

### With LineageOS and Webview Kiosk

Use [Webview Kiosk](https://webviewkiosk.nktnet.uk/docs/installation/) on
LineageOS builds that disable the Android overlay permission. Set **Web
Content → Home URL** to the dashboard URL. In **Setting Actions → Launcher**,
select Webview Kiosk as the default Home app. In **Appearance**, set
**Immersive Mode** to **Always On**, and set **Address Bar Mode** and
**Floating Toolbar Mode** to **Hidden**. Tap the upper-left quadrant ten
times to open the kiosk control panel with the toolbar hidden. Restart the
Spot and confirm it loads the dashboard fullscreen.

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
