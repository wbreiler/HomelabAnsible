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
## Automation

1. Choose **Terraform** to preview a new unprivileged Debian LXC or a VM with a Debian installer.
   Supply an Ed25519 public key for LXC root access. Complete VM setup through the direct node
   console using the displayed address and gateway. No new power ACL is granted to the console.
2. Choose **Ansible** for LibreSpeed or Show Dashboard. Select the full application or
   just service enablement/start. Check mode estimates changes and may report downloads.
3. Review the latest job and choose Apply or Discard within 15 minutes. Apply runs the saved
   Terraform plan or repeats the Ansible selection against current state. Services can restart.
4. Return to either page to check progress after closing the tab. One job runs at a time.
   The last 30 jobs retain up to 60 filtered events each. Catalog filenames below are reference only.

### CLI and Codex

From the repository root, use the same runner through SSH. The CLI reads the ignored
Nash Cloud deployment inventory. On another controller, set NASH_SSH to a trusted
SSH alias with administrator access to the same guest. Keep private keys on the controller.
Pocket ID protects the browser. SSH authenticates the CLI.

```sh
console/nash list
console/nash check librespeed --tag services
console/nash status
```

Open Ansible in the web UI to review that check. Discard it before starting another job.
To preview a new guest, choose a reserved ID from the list and run one command.

```sh
console/nash plan lxc ID nc-web01 --key ~/.ssh/lxc.pub
console/nash plan vm ID nc-build01 --cores 2 --memory 4096 --disk 32
```

Use the eight characters beside the job timestamp in the web UI for JOB_ID.
Run `console/nash status JOB_ID` to review it. Run `console/nash discard JOB_ID`
to cancel the review or `console/nash apply JOB_ID` to approve it. Check the target
and the latest events first. A disconnect leaves the job on the worker. Check status
before retrying. Use `console/nash --json list` for scripts and Codex.

The CLI and browser share the queue, history, approval window and worker state.
Direct terraform, deploy_guest.py and ansible-playbook commands use separate workflows.
They do not appear in this history. Run python3 console/test_cli.py for offline tests.

### Install the worker

Use the dedicated guest inventory from Deploy. Place protected runner.json and known_hosts
beside ca.pem in the private directory. Populate runner.json with endpoint (PVE HTTPS base URL
ending in /), node, bridge, vlan, gateway, dns (array), storage, lxc (template ID), vm (ISO ID),
slots (string VMID to reserved CIDR), and targets keyed by librespeed and show_dashboard
(each with id, name and address). Check cluster, HCP, retained installations, local definitions,
DHCP and static assignments before allocating slots. Keep this file on the provisioning controller.

Create a dedicated privilege-separated PVE token. Grant the user and token PVEAuditor at root,
PVEDatastoreUser on the destination datastore, PVESDNUser on the bridge VLAN and TerraformGuest
only on each reserved VMID. Deliver the full token ID, equals sign and secret over a protected
channel to root-only /etc/nash-runner/provision on the guest. Never copy personal keys or HCP logins.
Pin both target SSH host keys by address from a trusted management channel.

From proxmox/ run the following before the web playbook and after updating packaged plays.

```sh
ansible-playbook -i ../terraform/proxmox/artifacts/deploy/nash-cloud/inventory.yml nash-runner.yml
```

Authorize each generated /etc/nash-runner/TARGET.pub only on that target's root account with
`from="RUNNER_IP",restrict`. These keys have root command access on their assigned guest.
The worker pins the host key, checks hostname and passes only fixed playbooks, tags and inventory.
The web user has group access to the RPC socket. Only the worker loads provisioning credentials.

Keep /var/lib/nash-runner private and backed up. Each VMID has its own locked local Terraform
state. An apply attempt claims its slot even on failure. Inspect live PVE and local state before
manual recovery. Never erase a claim to retry a partial create. A service restart invalidates
open reviews and interrupts work. Check for active jobs before deployment. To retire the worker,
stop and disable nash-runner, revoke both target keys and PVE token/ACLs and retain state.
Verify with python3 test_runner.py from console/, check both preview types and discard each.
Do not run a live apply as a smoke test.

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
