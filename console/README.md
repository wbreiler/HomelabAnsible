# Nash Cloud

Nash Cloud runs on a dedicated Debian 13 LXC. The browser needs a LAN or
Tailscale route to the private HTTPS proxy. The service has no dependency on a
Mac, an SSH agent or a live checkout. It uses React and [Cloudscape](https://cloudscape.design/).

## Use the console

1. Open the configured private HTTPS name and sign in through Pocket ID.
2. Select **Instances** for QEMU or **Containers** for LXC. Search by guest name or VMID.
3. Open a guest to inspect disks, network configuration, snapshots and restore points.
4. Select **Start**, **Reboot** or **Shut down** and review the guest and host before confirmation.
5. Check **Activity log** and refresh for the result. Acceptance only means PVE accepted the request.

Reboot and shutdown interrupt workloads. The service checks the current VMID, name, host,
guest type and running state at confirmation. It never retries a power request.
Keep the proxy, identity provider, console and subnet router in the protected list.
Grant power permissions only on specific VMIDs. Review ACLs before VMID reuse.
Terraform owns provisioning, hardware, backup and HA policy.

The dashboard uses an in-memory snapshot. Check its timestamp and select **Refresh** for new data.
IP addresses come from guest configuration. DHCP addresses may appear as DHCP.
Backup sizes are logical. Backup guest names use current VMID assignments.
Replication and HA pages show policy. Check completed tasks before relying on recovery.
Automation lists tracked filenames from the last deployment.

## Deploy

Use the [Terraform guest workflow](../terraform/README.md#create-a-guest-and-install-its-application)
with the application identifier `nash_cloud`, name `nash-cloud`, two cores, 2048 MiB RAM and an
8 GiB disk. Verify the allocated static address, guest identity, template and provider permissions.
Review the creation-only plan. Never apply a full plan that changes unrelated guests.

Prepare the following protected inputs under
`terraform/proxmox/artifacts/deploy/nash-cloud/private/` with directory mode 0700 and files 0600.

| Input | Purpose |
| --- | --- |
| cloud.json | Private settings described below |
| ca.pem | PVE cluster CA for the API endpoints |
| pbs.pem | Trusted PBS certificate for its DNS name |
| tls.crt, tls.key | Guest HTTPS certificate for DNS name nash-cloud and its private key |

Register a standard public Pocket ID client with mandatory S256 PKCE, consent and the exact
`https://console.example.org/callback` URL. Set `CLIENT_ID`, `ISSUER`, `ORIGIN` (HTTPS without a trailing slash),
`SUBJECT` (owner's immutable Pocket ID subject), `PROXY` (the proxy source IP),
and a randomly generated `SECRET_KEY` of at least 32 bytes in the JSON. Only this subject can use the console.
Session cookies are host-only, secure and valid for four hours. Sign out clears the application session.

Set `PVE_HOSTS` to an array of management addresses covered by the cluster certificates.
Use a dedicated privilege-separated token in `PVE_TOKEN` with the PVE token ID, equals sign and secret.
Grant both principals PVEAuditor at root, plus VM.Audit and VM.PowerMgmt on each approved guest path.
The guest-level ACL replaces inherited permissions. Set `PROTECTED` to an array of excluded integer VMIDs.
Restrict PVE firewall access to TCP 8006 from the console address.

Set `PBS_HOST`, `PBS_IP`, `PBS_STORE`, `PBS_NS` and `PBS_TOKEN` (token ID, colon and secret).
Grant the PBS user and token DatastoreAudit only at the selected namespace.
Allow TCP 8007 from the console address. This keeps backup listing independent of PVE disk allocation privileges.

Build on the controller with Node.js 22.12+ and npm. From the repository root run:

```sh
cd console
npm ci
npm test
npm run build
python3 test_collect.py
cd ../terraform/proxmox
python3 scripts/deploy_guest.py nash-cloud.profile.json --plan-only
```

For a new guest, review the plan before running the same command without `--plan-only`.
For software updates on a provisioned guest use:

```sh
cd ../../proxmox
ansible-playbook -i ../terraform/proxmox/artifacts/deploy/nash-cloud/inventory.yml nash-cloud-guests.yml --check --diff
ansible-playbook -i ../terraform/proxmox/artifacts/deploy/nash-cloud/inventory.yml nash-cloud-guests.yml
```

Follow the [private proxy instructions](../proxmox/docs/local-services.md#nash-cloud).
Verify systemd status and zero unexpected restarts. Repeat the playbook and check for zero changes.
Run `python3 test_server.py` with the Debian runtime dependencies or pipe the test via
SSH to `cd /opt/nash-cloud && python3 -` on the guest. The test uses dummy credentials and a mocked power endpoint.
Verify that anonymous API requests fail and that the owner can view guest data.
Compare restore point counts with PVE. Do not power-cycle workloads during verification.

To suspend access, stop the Nash Cloud unit and revoke its API tokens. For software rollback,
rebuild the last known working revision and reapply the guest playbook. Keep credentials private.
