#!/bin/bash
# Only disposable local state. Return the encrypted fixture on stdout.
set -euo pipefail
umask 077
test "$(id -un)" = nash-controller
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
cat > recipient.pem
openssl x509 -in recipient.pem -noout -checkend 86400 >&2
cat > main.tf <<'HCL'
terraform {
  required_version = "1.17.0"
  backend "local" {}
}
resource "terraform_data" "fixture" {
  input = "nash-controller-lock-test"
}
HCL
tf() {
    env -i HOME="$work" PATH=/usr/local/bin:/usr/bin:/bin CHECKPOINT_DISABLE=1 terraform "$@" -input=false -no-color
}
tf init >&2
tf apply -auto-approve >&2
# Hold the local backend lock outside Terraform to simulate a competing writer.
python3 - <<'PYLOCK'
import fcntl
import os
import subprocess

with open("terraform.tfstate", "r+b") as state:
    fcntl.lockf(state, fcntl.LOCK_EX | fcntl.LOCK_NB)
    trial = subprocess.run(["terraform", "plan", "-input=false", "-no-color", "-lock-timeout=0s"],
                           env=dict(HOME=os.getcwd(), PATH="/usr/local/bin:/usr/bin:/bin", CHECKPOINT_DISABLE="1"),
                           capture_output=True, timeout=30)
    if trial.returncode != 1 or b"Error acquiring the state lock" not in trial.stderr:
        raise SystemExit("Competing plan did not report a lock conflict")
PYLOCK
tf plan -detailed-exitcode >&2
sha256sum main.tf terraform.tfstate > SHA256SUMS
tar -czf - main.tf terraform.tfstate SHA256SUMS |
    openssl cms -encrypt -aes-256-gcm -binary -outform DER -recip recipient.pem \
        -keyopt rsa_padding_mode:oaep -keyopt rsa_oaep_md:sha256
