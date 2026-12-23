#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
HOME=$(mktemp -d)
export HOME
trap 'rm -rf "$HOME"' EXIT
mkdir -m 700 "$HOME/.ssh"
ssh-keygen -q -t ed25519 -N '' -f "$HOME/.ssh/codex-admin-ca"
./codex-ssh approve atlas:124
cert=$(ssh-keygen -L -f "$HOME/.ssh/codex-admin-atlas:124-cert.pub")
grep -F 'codex-atlas' <<<"$cert"
grep -E 'force-command /usr/local/sbin/codex-command admin [0-9]{10} 124$' <<<"$cert"
grep -F 'Extensions: (none)' <<<"$cert"
if ./codex-ssh approve 'atlas:124;id' 2>/dev/null; then exit 1; fi
if SSH_ORIGINAL_COMMAND='status; id' bash files/codex-command read; then exit 1; fi
if SSH_ORIGINAL_COMMAND=id bash files/codex-command admin 1700000000 host; then exit 1; fi
