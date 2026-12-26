#!/usr/bin/env bash
# Usage: ./pbs-restore.sh <node> <vmid[,vmid,...]> [--force] [--start]
#
# Examples:
#   ./pbs-restore.sh atlas 103,114
#   ./pbs-restore.sh atlas 200 --no-start
#   ./pbs-restore.sh atlas 103,114 --no-force --no-start

set -euo pipefail

NODE="${1:-}"
VMIDS="${2:-}"

if [[ -z "$NODE" || -z "$VMIDS" ]]; then
  echo "Usage: $0 <node> <vmid[,vmid,...]> [--force] [--start]" >&2
  exit 1
fi

FORCE=false
START=false

[[ "$NODE" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]] || exit 2
shift 2
for arg in "$@"; do
  case "$arg" in
    --force) FORCE=true ;;
    --start) START=true ;;
    --no-force) FORCE=false ;;
    --no-start) START=false ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

# Build pbs_restore_containers JSON array from comma-separated VMIDs
CONTAINERS="["
first=true
if ! [[ "$VMIDS" =~ ^[1-9][0-9]{2,8}(,[1-9][0-9]{2,8})*$ ]]; then
  echo "Expected comma-separated VMIDs without spaces or empty fields" >&2
  exit 2
fi
IFS=',' read -ra VMID_LIST <<< "$VMIDS"
seen=,
for vmid in "${VMID_LIST[@]}"; do
  if [[ "$seen" == *",$vmid,"* ]]; then
    echo "Duplicate VMID: $vmid" >&2
    exit 2
  fi
  seen+="$vmid,"
  "$first" && first=false || CONTAINERS+=","
  CONTAINERS+="{\"vmid\": ${vmid}, \"force\": ${FORCE}, \"start_after_restore\": ${START}}"
done
CONTAINERS+="]"

EXTRA_VARS="{\"restore_from_pbs\": true, \"pbs_restore_node\": \"${NODE}\", \"pbs_restore_containers\": ${CONTAINERS}}"

echo "Restoring on node: ${NODE}"
echo "Containers:        ${VMIDS}"
echo "Force:             ${FORCE}"
echo "Start after:       ${START}"
echo

cd "$(dirname "$0")"
ansible-playbook -i inventory.yml site.yml --tags restore \
  -e "$EXTRA_VARS" \
  --ask-vault-pass
