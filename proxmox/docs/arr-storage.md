# Sonarr and Radarr NFS startup

Run `arr_storage.yml` from `proxmox/` against the guests directly. It reads
their existing IPv4 NFS entries in `/etc/fstab`. It can also mount explicitly
configured `arr_extra_nfs_mounts` before collecting storage dependencies.
It does not change exports, application paths, or network addresses.

Use an ignored inventory or a file outside the repository:

```yaml
arr_storage:
  hosts:
    sonarr:
      ansible_host: SONARR_IP
      arr_service: sonarr
    radarr:
      ansible_host: RADARR_IP
      arr_service: radarr
  vars:
    ansible_user: root
    ansible_python_interpreter: /usr/bin/python3
    # Optional storage already exported by the NFS server:
    arr_extra_nfs_mounts:
      - path: /mnt/downloads/torrents
        src: 192.0.2.10:/mnt/tank/downloads/torrents
```

```sh
ansible-playbook -i /path/to/private-inventory.yml arr_storage.yml --check --diff
ansible-playbook -i /path/to/private-inventory.yml arr_storage.yml
```

The ifupdown `networking.service` must finish, including an IPv4 route check
for each NFS server, before `network-online.target`. The playbook keeps IPv4
and IPv6 interface stanzas separate inside ifupdown2. Otherwise it can
apply the IPv4 DHCP method to manual IPv6 and wait indefinitely for DHCPv6. Each application requires
all configured NFS mounts, including nested download mounts. Drop-ins survive
application service-template updates. No running service is restarted by the
playbook.

For Deluge on TrueNAS, map its reported `/media/` path to the local torrent
mount in each arr download client. Use the same media UID/GID on both sides
and restrict a root-squashed export to the arr guest addresses. Archive is
private to Deluge and must not be mounted by the arr apps.

A systemd timer retries application activation each minute. Starting an
already active service does not restart it. For an intentional prolonged app
stop, stop its `APP-storage-retry.timer` first. The timer retries failed starts;
it does not detect a hung NFS server or provide storage redundancy.

After deployment, with explicit guest-reboot authorization, reboot one LXC at
a time. Confirm a changed guest boot ID, every fstab NFS target mounted, media
user access, HTTP `/ping`, and network → mounts → application ordering in the
boot journal. Check for failed units and ordering cycles. Repeat the playbook
to confirm `changed=0`. Host reboots are not part of this procedure.

To undo the DHCP fix, restore the backed-up
`/etc/network/ifupdown2/ifupdown2.conf` before the next boot.

Rollback: stop and disable the retry timer, restore backed-up overrides (or
remove the three files created by this playbook), then run
`systemctl daemon-reload`. If additional mounts were configured, remove their
fstab entries and unmount them separately. The application unit is intact.

## Manual IPv6 on other guests

If `systemctl list-jobs` shows `networking.service` waiting, inspect
`journalctl -b -u networking`, `ip -br addr` and `ps -C dhclient -o pid,ppid,args`.
Check for IPv4 DHCP and manual IPv6 on the same interface, repeated DHCPv6
solicitations, and no global IPv6 lease. Exclude guests that require DHCPv6.

Back up the guest's `/etc/network/ifupdown2/ifupdown2.conf`. Set
`ifaceobj_squash_internal=0` there to keep the two methods separate.
For an active wait, end only the verified DHCPv6 child for that interface
with `SIGTERM`. Preserve the IPv4 client. Check `systemctl is-active networking`,
`systemctl is-system-running`, the original IPv4 address and application health.
Use `ifup --no-act --verbose --force eth0` to check the next activation.
A dry run does not test a reboot. Restore the saved configuration to revert
the setting. The NFS playbook is specific to Sonarr and Radarr.
