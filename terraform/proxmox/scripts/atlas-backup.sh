#!/bin/bash
# Run from terraform/proxmox. Only encrypted bytes leave the Mac.
set -euo pipefail
umask 077
root=artifacts/atlas-local
test -s "$root/terraform.tfstate"
test -s "$root/pbs/terraform.tfstate"
test -s "$root/138/terraform/proxmox/terraform.tfstate"
file=$(mktemp)
trap 'rm -f "$file"' EXIT
COPYFILE_DISABLE=1 tar -C "$root" --exclude=.applying --exclude=.terraform --exclude='*.log' --exclude='*.tfplan' --exclude=.env -czf - . |
  openssl cms -encrypt -aes-256-gcm -binary -outform DER -out "$file" \
    -recip "$root/recovery.pem" -keyopt rsa_padding_mode:oaep -keyopt rsa_oaep_md:sha256
digest=$(shasum -a 256 "$file" | cut -d' ' -f1)
remote=$(cat <<'REMOTE'
set -euo pipefail
umask 077
STORAGE=mnemosyne
NAMESPACE=cluster-nash
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/input"
file="$work/input/terraform.cms"
cat >"$file"
openssl cms -cmsout -inform DER -in "$file" -out /dev/null
digest=$(sha256sum "$file" | cut -d' ' -f1)
storage=$(pvesh get "/storage/$STORAGE" --output-format json)
PBS_REPOSITORY=$(python3 -c 'import json,sys;r=json.load(sys.stdin);print(r["username"]+"@"+r["server"]+":"+r["datastore"])' <<<"$storage")
PBS_FINGERPRINT=$(python3 -c 'import json,sys;print(json.load(sys.stdin).get("fingerprint",""))' <<<"$storage")
export PBS_FINGERPRINT PBS_REPOSITORY PBS_PASSWORD_FILE="/etc/pve/priv/storage/$STORAGE.pw"
now=$(date +%s)
stamp=$(date -u -d "@$now" +%Y-%m-%dT%H:%M:%SZ)
proxmox-backup-client backup terraform.pxar:"$work/input" --ns "$NAMESPACE" --backup-type host --backup-id atlas-terraform --backup-time "$now"
proxmox-backup-client restore "host/atlas-terraform/$stamp" terraform.pxar "$work/restore" --ns "$NAMESPACE"
cmp "$file" "$work/restore/terraform.cms"
echo "$digest $stamp"
REMOTE
)
receipt=$(../../proxmox/codex-ssh admin atlas "$remote" < "$file" | tail -1)
[[ $receipt == "$digest "* ]] || exit 1
echo "$receipt" | tee -a "$root/backup-receipts"
