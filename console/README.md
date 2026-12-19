# Nash Cloud

Open [the local console](http://127.0.0.1:8765/) after startup.
The dashboard and 18 resource views use React and the [Cloudscape Design System](https://cloudscape.design/).
Use the header search to open pages, guests, hosts, pools and images.
Select the first column of a row to inspect its details. Guest details link to related disks, interfaces, snapshots and backups.

## Run on the controller

Use a trusted checkout with Git, Node.js 22.12+ or newer LTS, npm, Python 3.10+ and OpenSSH.
Follow the [repository SSH procedure](../AGENTS.md#persistent-ssh-sessions) for a PVE node.
The collector requires an existing root SSH master on port 22. Set PVE_SOCKET if the path differs.

From the repository root, replace the example hostname with the address used to open the master.

```sh
cd console
export PVE_HOST=pve.example.org
export PVE_SOCKET="$HOME/.ssh/sockets/root@$PVE_HOST:22"
ssh -S "$PVE_SOCKET" -O check "root@$PVE_HOST"
npm ci
npm run build
npm start
```

On subsequent starts, reuse the exports and run `npm start`. Stop with Ctrl+C.
Use `PORT` to select another loopback port. Rebuild after changing the frontend.
Run `node test.mjs` and `python3 test_collect.py` for offline checks.

## Access and data

Keep this unauthenticated service on a trusted single-user computer. Local processes can read inventory.
Do not expose it through a reverse proxy or bind it to the LAN.
The server sends the checked-out Python collector over the existing privileged connection on startup and on **Refresh**.
Review changes to the collector before use. The collector runs only PVE GET queries and reads guest configurations.
The browser cannot supply an SSH destination, command or file path for collection.

Refresh takes about 30–60 seconds on the tested cluster. The server keeps inventory in memory.
Check the timestamp and any warning about missing sources. If the SSH master expires, reconnect and select **Refresh**.
A failed connection retains the previous inventory until the server stops.

- The graph shows PVE host samples for the past hour. Shared storage appears once.
- IP addresses come from configured interfaces. DHCP reservations and addresses assigned inside guests require separate checks.
- Backup rows show PVE-visible restore points. Guest names reflect current VMID assignments, which can change. Check the volume ID and timestamp before recovery.
- HA and replication show configuration. They do not establish successful recovery or replication.
- Terraform and Ansible show tracked file paths from the local checkout. The console never applies plans, runs playbooks or changes infrastructure.
