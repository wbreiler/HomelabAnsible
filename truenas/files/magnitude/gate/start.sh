#!/bin/sh
set -eu
root=/tmp/queued-inference
mkdir -p "$root/bin"
cp /opt/magnitude/inference/installation.json "$root/installation.json"
ln -sfn /gpu-code/gate "$root/bin/magnitude-inference"
for dir in runtime catalog; do ln -sfn "/opt/magnitude/inference/$dir" "$root/$dir"; done
export MAGNITUDE_ICN_PATH="$root/installation.json"
exec magnitude serve
