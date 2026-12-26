#!/usr/bin/env bash
# update-modpack.sh — Modrinth and CurseForge modpack update script
# Sources config from /etc/minecraft/update.conf or --config path.

set -euo pipefail

###############################################################################
# Defaults & arg parsing
###############################################################################

CONFIG_FILE="/etc/minecraft/update.conf"
DRY_RUN=false
NO_WAIT=false
LOG_FILE="${LOG_FILE:-/var/log/minecraft-update.log}"
MODRINTH_API="https://api.modrinth.com/v2"
CF_API="https://api.curseforge.com/v1"
UA="MinecraftLXCAnsible/1.0 (will.breiler@gmail.com)"
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PACK_ARCHIVE_HELPER="${SCRIPT_DIR}/pack_archive.py"

as_minecraft() { runuser -u minecraft -- "$@"; }
curl_https() { curl -q --proto '=https' --proto-redir '=https' -fsSL "$@"; }
minecraft_curl_https() { as_minecraft curl -q --proto '=https' --proto-redir '=https' -fsSL "$@"; }

curl_config_escape() {
    local value="$1"
    value="${value//\\/\\\\}"
    value="${value//\"/\\\"}"
    value="${value//$'\n'/\\n}"
    value="${value//$'\r'/\\r}"
    printf '%s' "$value"
}

extract_pack() {
    as_minecraft python3 "$PACK_ARCHIVE_HELPER" extract "$@"
}

usage() {
    echo "Usage: $0 [--config <path>] [--dry-run] [--no-wait]" >&2
    exit 1
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --config)   shift; CONFIG_FILE="${1:?--config requires a path argument}" ;;
        --dry-run)  DRY_RUN=true ;;
        --no-wait)  NO_WAIT=true ;;
        -h|--help)  usage ;;
        *)          echo "Unknown argument: $1" >&2; usage ;;
    esac
    shift
done

###############################################################################
# Logging helpers
###############################################################################

MAX_LOG_BYTES=$((10 * 1024 * 1024))

rotate_log() {
    if [[ -f "$LOG_FILE" ]]; then
        local size
        size=$(stat -c%s "$LOG_FILE" 2>/dev/null || echo 0)
        if (( size > MAX_LOG_BYTES )); then
            mv "$LOG_FILE" "${LOG_FILE}.1"
        fi
    fi
}

log() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] $*"
    echo "$msg"
    rotate_log
    echo "$msg" >> "$LOG_FILE"
}

###############################################################################
# Hermes notification helper
###############################################################################

hermes_notify() {
    local message="$1"
    if [[ -z "${HERMES_RELAY_URL:-}" ]]; then
        log "WARN: HERMES_RELAY_URL not set; skipping notification."
        return 0
    fi
    local payload
    payload=$(jq -nc --arg content "$message" '{"content": $content}')
    printf 'url = "%s"\n' "$(curl_config_escape "$HERMES_RELAY_URL")" | curl_https --config - \
        -H "Content-Type: application/json" \
        -d "$payload" \
        || log "WARN: Hermes notification failed (non-fatal)."
}

###############################################################################
# Error handler
###############################################################################

PACK_NAME_SAFE="unknown pack"
SERVICE=""
SERVICE_WAS_RUNNING=false
TRANSACTION=false
MODS_STAGE=""
RUNNING_VERSION_TMP=""
EXTRA_MODS_TMP=""

# Record the recovery path before moving. Refuse to remove data without its expected backup.
declare -a REPLACED=()
declare -A SAVED=()
save_original() {
    local name="$1" saved="$ROLLBACK_DIR/$1" live="$MINECRAFT_DIR/$1"
    if [[ "$name" == mods ]]; then saved="$BACKUP_DIR"; fi
    local exists
    exists=$(as_minecraft bash -c 'if [[ -e "$1" || -L "$1" ]]; then echo yes; else echo no; fi' _ "$live")
    if [[ "$exists" == yes ]]; then
        SAVED[$name]="$saved"
    fi
    REPLACED+=("$name")
    if [[ "$exists" == yes ]]; then
        as_minecraft mv -T -- "$live" "$saved"
    fi
}

rollback() {
    local name live
    if [[ "$SERVICE_WAS_RUNNING" == true ]]; then
        systemctl stop "$SERVICE" || return 1
    fi
    local state
    state=$(systemctl show "$SERVICE" --property=ActiveState --value) || return 1
    [[ "$state" == inactive || "$state" == failed ]] || return 1
    log "Rolling back mod directory, launcher and version markers..."
    for name in "${REPLACED[@]}"; do
        live="$MINECRAFT_DIR/$name"
        if [[ -n "${SAVED[$name]:-}" ]]; then
            as_minecraft test -e "${SAVED[$name]}" || as_minecraft test -L "${SAVED[$name]}" || return 1
        fi
        as_minecraft rm -rf -- "$live" || return 1
        if [[ -n "${SAVED[$name]:-}" ]]; then
            as_minecraft mv -T -- "${SAVED[$name]}" "$live" || return 1
            as_minecraft test -e "$live" || as_minecraft test -L "$live" || return 1
        fi
    done
    as_minecraft rmdir -- "$ROLLBACK_DIR" || return 1
    if [[ "$SERVICE_WAS_RUNNING" == true ]]; then
        systemctl start "$SERVICE" && verify_service_started || return 1
    fi
}

on_error() {
    local exit_code=${2:-$?}
    if (( BASH_SUBSHELL > 0 )); then exit "$exit_code"; fi
    local error_msg="Script error at line ${1:-unknown} (exit ${exit_code})"
    trap - ERR INT TERM HUP
    set +e
    if [[ "$TRANSACTION" == true ]]; then
        rollback || error_msg+=". Recovery failed. Inspect $ROLLBACK_DIR and $BACKUP_DIR before starting $SERVICE."
    fi
    log "ERROR: $error_msg"
    hermes_notify "❌ Update failed for ${PACK_NAME_SAFE}: ${error_msg}"
    exit "$exit_code"
}

# Inherit ERR in functions, but recover only once in the parent shell.
set -E
trap 'on_error $LINENO' ERR

###############################################################################
# Load and validate config
###############################################################################

if [[ ! -f "$CONFIG_FILE" ]]; then
    log "ERROR: Config file not found: $CONFIG_FILE"
    exit 1
fi

# shellcheck source=/dev/null
source "$CONFIG_FILE"
export -n CURSEFORGE_API_KEY HERMES_RELAY_URL

PACK_SOURCE="${PACK_SOURCE:-modrinth}"
MINECRAFT_DIR="${MINECRAFT_DIR:-/opt/minecraft}"
CURRENT_VERSION_FILE="${MINECRAFT_DIR}/.current_version"
RUNNING_VERSION_FILE="${MINECRAFT_DIR}/.running_version"
CURRENT_EXCLUDES_FILE="${MINECRAFT_DIR}/.current_excludes"
CURRENT_EXTRA_MODS_FILE="${MINECRAFT_DIR}/.current_extra_mods"
MODS_DIR="${MINECRAFT_DIR}/mods"
PACK_NAME_SAFE="${PACK_NAME:-unknown pack}"

for var in PACK_NAME INSTANCE_NAME MC_VERSION LOADER; do
    if [[ -z "${!var:-}" ]]; then
        log "ERROR: Required variable ${var} is not set in ${CONFIG_FILE}"
        exit 1
    fi
done

SERVICE="minecraft@${INSTANCE_NAME}.service"

record_running_version() {
    local version_id="$1"
    RUNNING_VERSION_TMP=$(as_minecraft mktemp "${MINECRAFT_DIR}/.running_version.XXXXXX")
    printf '%s\n' "$version_id" | as_minecraft tee "$RUNNING_VERSION_TMP" >/dev/null
    as_minecraft chmod 0644 "$RUNNING_VERSION_TMP"
    as_minecraft mv -T -- "$RUNNING_VERSION_TMP" "$RUNNING_VERSION_FILE"
    RUNNING_VERSION_TMP=""
}

verify_service_started() {
    local verify_delay="${SERVICE_VERIFY_DELAY:-10}"
    if (( verify_delay > 0 )); then
        log "Waiting ${verify_delay}s to verify ${SERVICE} remains active..."
        sleep "$verify_delay"
    fi
    if ! systemctl is-active --quiet "$SERVICE"; then
        log "ERROR: ${SERVICE} did not remain active after restart."
        return 1
    fi
    log "Verified ${SERVICE} is active."
}

case "$PACK_SOURCE" in
    modrinth)
        if [[ -z "${MODPACK_SLUG:-}" ]]; then
            log "ERROR: MODPACK_SLUG is required for PACK_SOURCE=modrinth"
            exit 1
        fi
        ;;
    curseforge)
        for var in CURSEFORGE_PROJECT_ID CURSEFORGE_API_KEY; do
            if [[ -z "${!var:-}" ]]; then
                log "ERROR: ${var} is required for PACK_SOURCE=curseforge"
                exit 1
            fi
        done
        ;;
    *)
        log "ERROR: Unknown PACK_SOURCE '${PACK_SOURCE}'. Must be 'modrinth' or 'curseforge'."
        exit 1
        ;;
esac

declare -A CF_EXCLUDE_SET
for _id in ${EXCLUDE_CF_PROJECTS:-}; do
    CF_EXCLUDE_SET["$_id"]=1
done

log "=== Update check: ${PACK_NAME} (${PACK_SOURCE}, MC ${MC_VERSION}, ${LOADER}) ==="
[[ "$DRY_RUN"  == true ]] && log "DRY-RUN mode: no changes will be applied."
[[ "$NO_WAIT"  == true ]] && log "NO-WAIT mode: skipping 5-minute countdown."

###############################################################################
# CurseForge helpers
###############################################################################

cf_loader_id() {
    # CurseForge modLoaderType enum
    case "${LOADER,,}" in
        forge)    echo 1 ;;
        fabric)   echo 4 ;;
        quilt)    echo 5 ;;
        neoforge) echo 6 ;;
        *)        echo 0 ;;
    esac
}

cf_get() {
    printf 'header = "x-api-key: %s"\n' "$(curl_config_escape "$CURSEFORGE_API_KEY")" | curl_https --config - \
        -H "Accept: application/json" \
        -H "User-Agent: ${UA}" \
        -- "${CF_API}${1}"
}

# Installs the Forge/NeoForge server loader (run.sh, run.bat, libraries/) from
# the official installer given an exact loader version string (e.g. "47.4.20").
install_loader_version() {
    local loader_version="$1"
    if [[ ! "$loader_version" =~ ^[0-9][A-Za-z0-9._+-]*$ ]]; then
        log "ERROR: Invalid ${LOADER} loader version."
        exit 1
    fi
    local installer_url installer_jar
    if [[ "${LOADER,,}" == "forge" ]]; then
        installer_url="https://maven.minecraftforge.net/net/minecraftforge/forge/${MC_VERSION}-${loader_version}/forge-${MC_VERSION}-${loader_version}-installer.jar"
    else
        installer_url="https://maven.neoforged.net/releases/net/neoforged/neoforge/${loader_version}/neoforge-${loader_version}-installer.jar"
    fi
    log "Installing ${LOADER} ${loader_version} server..."
    installer_jar=$(mktemp --suffix='.jar' "${ROOT_STAGE}/loader.XXXXXX")
    curl_https -H "User-Agent: ${UA}" -o "$installer_jar" -- "$installer_url"
    chgrp minecraft "$installer_jar"
    chmod 0640 "$installer_jar"
    if [[ -z "$INFRA_TMP" ]]; then
        INFRA_TMP=$(as_minecraft mktemp -d "${MINECRAFT_DIR}/.infra.stage.XXXXXX")
    fi
    as_minecraft bash -c 'cd "$1" && exec java -jar "$2" --installServer' _ "$INFRA_TMP" "$installer_jar"
    rm -f "$installer_jar"
    if as_minecraft test -f "${INFRA_TMP}/run.sh"; then
        log "${LOADER} ${loader_version} server installed."
    else
        log "ERROR: ${LOADER} installer ran but run.sh was not produced."
        exit 1
    fi
}

# Looks up the exact Forge/NeoForge version a Modrinth-distributed pack depends
# on, by downloading its mrpack and reading modrinth.index.json. Used as a
# fallback when a CurseForge server pack doesn't bundle the loader itself.
lookup_loader_version_via_modrinth() {
    local slug="$1" download_url mrpack index_tmp result
    download_url=$(curl_https -H "User-Agent: ${UA}" \
        -- "${MODRINTH_API}/project/${slug}/version?game_versions=%5B%22${MC_VERSION}%22%5D&loaders=%5B%22${LOADER,,}%22%5D" \
        | jq -r '[.[] | select(.version_type == "release")] | sort_by(.date_published) | reverse | .[0] | (.files[] | select(.primary == true) | .url) // empty') || return 1
    [[ -n "$download_url" ]] || return 1
    mrpack="$ROOT_STAGE/lookup.mrpack.zip"
    index_tmp="$EXTRACT_TMP/lookup"
    curl_https -H "User-Agent: ${UA}" -o "$mrpack" -- "$download_url" || return 1
    chgrp minecraft "$mrpack" || return 1
    chmod 0640 "$mrpack" || return 1
    extract_pack "$mrpack" "$index_tmp" "modrinth.index.json" >/dev/null || return 1
    result=$(as_minecraft jq -r --arg l "${LOADER,,}" '.dependencies[$l] // empty' "${index_tmp}/modrinth.index.json") || return 1
    [[ -n "$result" ]] || return 1
    echo "$result"
}

###############################################################################
# Fetch latest version
###############################################################################

DOWNLOAD_URL=""
CF_DOWNLOAD_METHOD=""   # "server_pack" or "manifest"

if [[ "$PACK_SOURCE" == "modrinth" ]]; then

    log "Querying Modrinth API for ${MODPACK_SLUG}..."
    VERSIONS_JSON=$(curl_https \
        -H "User-Agent: ${UA}" \
        -- "${MODRINTH_API}/project/${MODPACK_SLUG}/version?game_versions=%5B%22${MC_VERSION}%22%5D&loaders=%5B%22${LOADER}%22%5D")

    LATEST_VERSION=$(echo "$VERSIONS_JSON" | jq -r '
        [.[] | select(.version_type == "release")]
        | sort_by(.date_published) | reverse | .[0]
        | {id, name, date_published,
           download_url: (.files[] | select(.primary == true) | .url)}
    ')

    if [[ -z "$LATEST_VERSION" || "$LATEST_VERSION" == "null" ]]; then
        log "ERROR: No stable release found for ${MODPACK_SLUG} on MC ${MC_VERSION} / ${LOADER}."
        hermes_notify "❌ Update check failed for ${PACK_NAME}: no stable Modrinth release found."
        exit 1
    fi

    LATEST_ID=$(echo "$LATEST_VERSION"   | jq -r '.id')
    LATEST_NAME=$(echo "$LATEST_VERSION" | jq -r '.name')
    DOWNLOAD_URL=$(echo "$LATEST_VERSION" | jq -r '.download_url')

elif [[ "$PACK_SOURCE" == "curseforge" ]]; then

    log "Querying CurseForge API for project ${CURSEFORGE_PROJECT_ID}..."
    loader_id=$(cf_loader_id)
    FILES_JSON=$(cf_get "/mods/${CURSEFORGE_PROJECT_ID}/files?gameVersion=${MC_VERSION}&modLoaderType=${loader_id}&pageSize=50")

    CF_FILE_JSON=$(echo "$FILES_JSON" | jq -r '
        [.data[] | select(.releaseType == 1)]
        | sort_by(.fileDate) | reverse | .[0]
    ')

    if [[ -z "$CF_FILE_JSON" || "$CF_FILE_JSON" == "null" ]]; then
        log "ERROR: No stable release found for CurseForge project ${CURSEFORGE_PROJECT_ID} on MC ${MC_VERSION}."
        hermes_notify "❌ Update check failed for ${PACK_NAME}: no stable CurseForge release found."
        exit 1
    fi

    LATEST_ID=$(echo "$CF_FILE_JSON"   | jq -r '.id')
    LATEST_NAME=$(echo "$CF_FILE_JSON" | jq -r '.displayName')
    CF_SERVER_PACK_ID=$(echo "$CF_FILE_JSON" | jq -r '.serverPackFileId // empty')

    if [[ -n "$CF_SERVER_PACK_ID" ]]; then
        log "Server pack available (file ID: ${CF_SERVER_PACK_ID}). Fetching download URL..."
        SP_URL=$(cf_get "/mods/${CURSEFORGE_PROJECT_ID}/files/${CF_SERVER_PACK_ID}/download-url" | jq -r '.data // empty')
        if [[ -n "$SP_URL" ]]; then
            DOWNLOAD_URL="$SP_URL"
            CF_DOWNLOAD_METHOD="server_pack"
            log "Will use server pack."
        else
            log "WARN: Server pack URL is CDN-restricted. Falling back to manifest method."
        fi
    fi

    if [[ -z "$DOWNLOAD_URL" ]]; then
        CLIENT_URL=$(echo "$CF_FILE_JSON" | jq -r '.downloadUrl // empty')
        if [[ -z "$CLIENT_URL" ]]; then
            log "ERROR: No download URL for CurseForge pack (project ${CURSEFORGE_PROJECT_ID}, file ${LATEST_ID})."
            hermes_notify "❌ Update check failed for ${PACK_NAME}: CurseForge download URL unavailable."
            exit 1
        fi
        DOWNLOAD_URL="$CLIENT_URL"
        CF_DOWNLOAD_METHOD="manifest"
        log "Will use client pack + manifest."
    fi

fi

log "Latest: ${LATEST_NAME} (ID: ${LATEST_ID})"

###############################################################################
# Extra standalone Modrinth mods (layered on top of the modpack, e.g. add-ons
# not bundled by the pack author). Space-separated slugs in EXTRA_MODRINTH_MODS.
###############################################################################

declare -A EXTRA_MOD_VERSIONS
EXTRA_MOD_COUNT=0
EXTRA_MODS_SIG=""
for _slug in ${EXTRA_MODRINTH_MODS:-}; do
    _extra_version_id=$(curl_https \
        -H "User-Agent: ${UA}" \
        -- "${MODRINTH_API}/project/${_slug}/version?game_versions=%5B%22${MC_VERSION}%22%5D&loaders=%5B%22${LOADER}%22%5D" \
        | jq -r '[.[] | select(.version_type == "release")] | sort_by(.date_published) | reverse | .[0].id // empty')
    if [[ -z "$_extra_version_id" ]]; then
        log "ERROR: No stable release found for extra mod '${_slug}' on MC ${MC_VERSION} / ${LOADER}."
        hermes_notify "❌ Update check failed for ${PACK_NAME}: no stable Modrinth release found for extra mod ${_slug}."
        exit 1
    fi
    EXTRA_MOD_VERSIONS["$_slug"]="$_extra_version_id"
    EXTRA_MOD_COUNT=$(( EXTRA_MOD_COUNT + 1 ))
    EXTRA_MODS_SIG+="${_slug}@${_extra_version_id} "
done
EXTRA_MODS_SIG="${EXTRA_MODS_SIG% }"

###############################################################################
# Compare against current version
###############################################################################

CURRENT_ID="(none)"
as_minecraft test -f "$CURRENT_VERSION_FILE" && CURRENT_ID=$(as_minecraft cat -- "$CURRENT_VERSION_FILE")

CURRENT_EXCLUDES=""
as_minecraft test -f "$CURRENT_EXCLUDES_FILE" && CURRENT_EXCLUDES=$(as_minecraft cat -- "$CURRENT_EXCLUDES_FILE")

CURRENT_EXTRA_MODS=""
as_minecraft test -f "$CURRENT_EXTRA_MODS_FILE" && CURRENT_EXTRA_MODS=$(as_minecraft cat -- "$CURRENT_EXTRA_MODS_FILE")

RUNNING_ID="(unknown)"
as_minecraft test -f "$RUNNING_VERSION_FILE" && RUNNING_ID=$(as_minecraft cat -- "$RUNNING_VERSION_FILE")

log "Installed: ${CURRENT_ID}"

if [[ "$CURRENT_ID" == "$LATEST_ID" && "$CURRENT_EXCLUDES" == "${EXCLUDE_CF_PROJECTS:-}" && "$CURRENT_EXTRA_MODS" == "$EXTRA_MODS_SIG" ]]; then
    if systemctl is-active --quiet "$SERVICE" 2>/dev/null && [[ "$RUNNING_ID" != "$CURRENT_ID" ]]; then
        if [[ "$DRY_RUN" == true ]]; then
            log "Installed version is current, but its restart is unverified; would restart ${SERVICE}."
            exit 0
        fi
        log "Installed version is current, but running version is ${RUNNING_ID}; restarting ${SERVICE}..."
        systemctl restart "$SERVICE"
        verify_service_started
        record_running_version "$CURRENT_ID"
        log "Restarted ${SERVICE} with ${LATEST_NAME}."
        hermes_notify "✅ Restarted ${PACK_NAME} with ${LATEST_NAME}."
        exit 0
    fi
    log "Already up to date. Exiting."
    exit 0
elif [[ "$CURRENT_ID" == "$LATEST_ID" ]]; then
    log "Pack version unchanged but exclusion list or extra mods changed — reinstalling."
fi

log "Update: ${CURRENT_ID} → ${LATEST_ID} (${LATEST_NAME})"

if [[ "$DRY_RUN" == true ]]; then
    hermes_notify "🔍 [Dry-run] Update available for ${PACK_NAME}: ${CURRENT_ID} → ${LATEST_NAME}. No changes applied."
    exit 0
fi

###############################################################################
# Announce + countdown
###############################################################################

hermes_notify "⏳ Update available for ${PACK_NAME}: ${CURRENT_ID} → ${LATEST_NAME}. Updating in 5 minutes..."

if [[ "$NO_WAIT" == true ]]; then
    log "Skipping countdown (--no-wait)."
else
    log "Sleeping 300 seconds before applying update..."
    sleep 300
fi

TIMESTAMP=$(date '+%Y%m%d_%H%M%S')
BACKUP_DIR="${MINECRAFT_DIR}/mods.bak.${TIMESTAMP}"
MODS_STAGE=$(as_minecraft mktemp -d "${MINECRAFT_DIR}/.mods.stage.XXXXXX")
log "Building new mod directory in ${MODS_STAGE}."

###############################################################################
# Download pack
###############################################################################

ROOT_STAGE=$(mktemp -d /var/tmp/minecraft-update.XXXXXX)
chgrp minecraft "$ROOT_STAGE"
chmod 0750 "$ROOT_STAGE"
PACK_FILE="${ROOT_STAGE}/pack.zip"
EXTRACT_TMP=""
INFRA_TMP=""
VERSION_TMP=""
EXCLUDES_TMP=""

cleanup() {
    rm -rf -- "$ROOT_STAGE"
    [[ -n "${VERSION_TMP:-}" ]] && as_minecraft rm -f -- "$VERSION_TMP"
    [[ -n "${EXCLUDES_TMP:-}" ]] && as_minecraft rm -f -- "$EXCLUDES_TMP"
    [[ -n "${EXTRA_MODS_TMP:-}" ]] && as_minecraft rm -f -- "$EXTRA_MODS_TMP"
    [[ -n "${RUNNING_VERSION_TMP:-}" ]] && as_minecraft rm -f -- "$RUNNING_VERSION_TMP"
    if [[ -n "${MODS_STAGE:-}" ]] && as_minecraft test -d "$MODS_STAGE"; then
        as_minecraft rm -rf -- "$MODS_STAGE"
    fi
    if [[ -n "${EXTRACT_TMP:-}" ]]; then
        as_minecraft rm -rf -- "$EXTRACT_TMP"
    fi
    if [[ -n "${INFRA_TMP:-}" ]]; then
        as_minecraft rm -rf -- "$INFRA_TMP"
    fi
}
trap 'cleanup' EXIT

log "Downloading: ${DOWNLOAD_URL}"
if [[ "$PACK_SOURCE" == "curseforge" ]]; then
    printf 'header = "x-api-key: %s"\n' "$(curl_config_escape "$CURSEFORGE_API_KEY")" | curl_https --config - \
        -H "User-Agent: ${UA}" \
        -o "$PACK_FILE" \
        -- "$DOWNLOAD_URL"
else
    curl_https \
        -H "User-Agent: ${UA}" \
        -o "$PACK_FILE" \
        -- "$DOWNLOAD_URL"
fi
chgrp minecraft "$PACK_FILE"
chmod 0640 "$PACK_FILE"
log "Download complete. $(du -h "$PACK_FILE" | cut -f1) (${DOWNLOAD_URL##*/})"

###############################################################################
# Extract mods
###############################################################################

EXTRACT_TMP=$(as_minecraft mktemp -d --tmpdir mc-pack-XXXXXX)

if [[ "$PACK_SOURCE" == "modrinth" ]]; then

    INDEX="${EXTRACT_TMP}/modrinth.index.json"
    extract_pack "$PACK_FILE" "$EXTRACT_TMP" "modrinth.index.json"
    if as_minecraft test -f "$INDEX"; then
        as_minecraft python3 "$PACK_ARCHIVE_HELPER" assemble "$PACK_FILE" "$EXTRACT_TMP/overrides"
    else
        extract_pack "$PACK_FILE" "$EXTRACT_TMP" "overrides/*" "server-overrides/*"
        if as_minecraft test -d "$EXTRACT_TMP/server-overrides"; then
            as_minecraft mkdir -p "$EXTRACT_TMP/overrides"
            as_minecraft cp -a -- "$EXTRACT_TMP/server-overrides/." "$EXTRACT_TMP/overrides/"
        fi
    fi

    # Bootstrap the Forge/NeoForge server loader (run.sh, run.bat, libraries/) on
    # first install. Modrinth mrpacks only ship mods — unlike a CurseForge server
    # pack, they never bundle the loader itself. modrinth.index.json declares the
    # exact loader version to install under .dependencies.forge / .dependencies.neoforge.
    if [[ "${LOADER,,}" == "forge" || "${LOADER,,}" == "neoforge" ]] && ! as_minecraft test -f "${MINECRAFT_DIR}/run.sh"; then
        if ! as_minecraft test -f "$INDEX"; then
            log "ERROR: modrinth.index.json missing; cannot determine ${LOADER} version to install."
            exit 1
        fi
        LOADER_VERSION=$(as_minecraft jq -r --arg l "${LOADER,,}" '.dependencies[$l] // empty' "$INDEX")
        if [[ -z "$LOADER_VERSION" ]]; then
            log "ERROR: modrinth.index.json has no dependencies.${LOADER,,} entry; cannot install ${LOADER} server."
            exit 1
        fi
        install_loader_version "$LOADER_VERSION"
    fi

elif [[ "$PACK_SOURCE" == "curseforge" && "$CF_DOWNLOAD_METHOD" == "server_pack" ]]; then

    extract_pack "$PACK_FILE" "$EXTRACT_TMP" "mods/*"
    if as_minecraft test -d "${EXTRACT_TMP}/mods" && [[ -n "$(as_minecraft ls -A "${EXTRACT_TMP}/mods" 2>/dev/null)" ]]; then
        as_minecraft cp -a -- "${EXTRACT_TMP}/mods/." "$MODS_STAGE/"
        log "Mods extracted from server pack mods/."
    else
        # Some server packs put JARs at the root alongside launcher files
        log "No mods/ dir in server pack; extracting .jar files from root..."
        extract_pack "$PACK_FILE" "$MODS_STAGE" "*.jar"
        log "Extracted .jar files from server pack root."
    fi

    # Extract NeoForge/Forge launcher infrastructure so run.sh and libraries/
    # stay in sync with the pack version whenever NeoForge is updated.
    INFRA_TMP=$(as_minecraft mktemp -d "${MINECRAFT_DIR}/.infra.stage.XXXXXX")
    log "Extracting launcher infrastructure (libraries/, run.sh) from server pack..."
    extract_pack "$PACK_FILE" "$INFRA_TMP" "libraries/*" "run.sh" "run.bat"
    if as_minecraft test -d "${INFRA_TMP}/libraries"; then
        log "Launcher libraries staged."
    else
        log "WARN: No libraries/ in server pack; NeoForge/Forge may not be installed."
    fi

elif [[ "$PACK_SOURCE" == "curseforge" && "$CF_DOWNLOAD_METHOD" == "manifest" ]]; then

    extract_pack "$PACK_FILE" "$EXTRACT_TMP" "manifest.json" "overrides/*"

    MANIFEST="${EXTRACT_TMP}/manifest.json"
    MOD_COUNT=$(as_minecraft jq -es 'if length == 1 and (.[0].files | type == "array")
        then .[0].files | length else error("Invalid manifest files array") end' "$MANIFEST")
    as_minecraft jq -c '.files[]' "$MANIFEST" > "$ROOT_STAGE/files"
    log "Downloading ${MOD_COUNT} mods from CurseForge manifest..."

    FAILED_MODS=0
    MOD_NUM=0
    while IFS= read -r mod_entry; do
        proj_id=$(echo "$mod_entry" | jq -r '.projectID')
        file_id=$(echo "$mod_entry" | jq -r '.fileID')
        if [[ ! "$proj_id" =~ ^[0-9]+$ || ! "$file_id" =~ ^[0-9]+$ ]]; then
            log "ERROR: CurseForge manifest project/file IDs must be numeric."
            exit 1
        fi
        required=$(echo "$mod_entry" | jq -r '.required != false')
        MOD_NUM=$(( MOD_NUM + 1 ))

        if [[ -n "${CF_EXCLUDE_SET[${proj_id}]:-}" ]]; then
            log "[${MOD_NUM}/${MOD_COUNT}] Skipping excluded project ${proj_id} (client-only mod)."
            continue
        fi

        if ! mod_url=$(cf_get "/mods/${proj_id}/files/${file_id}/download-url" | jq -r '.data // empty'); then
            if [[ "$required" == "true" ]]; then
                log "ERROR: Required mod ${proj_id}/${file_id}: download-url API lookup failed."
                FAILED_MODS=$(( FAILED_MODS + 1 ))
            else
                log "WARN: Optional mod ${proj_id}/${file_id}: download-url API lookup failed. Skipping."
            fi
            continue
        fi

        if [[ -z "$mod_url" ]]; then
            if [[ "$required" == "true" ]]; then
                log "ERROR: Required mod ${proj_id}/${file_id} has no download URL (CDN restricted)."
                FAILED_MODS=$(( FAILED_MODS + 1 ))
            else
                log "WARN: Optional mod ${proj_id}/${file_id} has no download URL. Skipping."
            fi
            continue
        fi

        filename=$(basename "${mod_url%%\?*}")
        log "[${MOD_NUM}/${MOD_COUNT}] ${filename}"
        minecraft_curl_https \
            -H "User-Agent: ${UA}" \
            -o "${MODS_STAGE}/${filename}" \
            -- "$mod_url" \
        || {
            as_minecraft rm -f -- "${MODS_STAGE}/${filename}"
            if [[ "$required" == "true" ]]; then
                log "ERROR: Required mod ${proj_id}/${file_id} failed to download."
                FAILED_MODS=$(( FAILED_MODS + 1 ))
            else
                log "WARN: Optional mod ${proj_id}/${file_id} failed to download."
            fi
        }

    done < "$ROOT_STAGE/files"

    if (( FAILED_MODS > 0 )); then
        log "ERROR: ${FAILED_MODS} required mod(s) could not be downloaded; live installation is unchanged."
        exit 1
    fi

fi

OVERRIDES="$EXTRACT_TMP/overrides"
if as_minecraft test -d "$OVERRIDES"; then
    if as_minecraft test -d "$OVERRIDES/mods"; then
        as_minecraft cp -a -- "$OVERRIDES/mods/." "$MODS_STAGE/"
    fi
    as_minecraft find "$OVERRIDES" -mindepth 1 -maxdepth 1 ! -name mods -print0 > "$ROOT_STAGE/overrides"
    while IFS= read -r -d '' path; do
        case "${path##*/}" in
            .*|mods.bak.*|run.sh|run.bat|libraries|server.jar)
                log "ERROR: Reserved override path: $path"
                exit 1 ;;
        esac
    done < "$ROOT_STAGE/overrides"
fi

if [[ "$PACK_SOURCE" == curseforge && ("${LOADER,,}" == forge || "${LOADER,,}" == neoforge) ]] &&
   ! as_minecraft test -f "$MINECRAFT_DIR/run.sh" &&
   { [[ -z "$INFRA_TMP" ]] || ! as_minecraft test -f "$INFRA_TMP/run.sh"; }; then
    if [[ ! "${MODPACK_SLUG:-}" =~ ^[A-Za-z0-9_-]+$ ]]; then
        log "ERROR: MODPACK_SLUG is required to look up the missing ${LOADER} launcher."
        exit 1
    fi
    if ! LOOKUP_VERSION=$(lookup_loader_version_via_modrinth "$MODPACK_SLUG"); then
        log "ERROR: Could not determine the ${LOADER} version for ${MODPACK_SLUG}."
        exit 1
    fi
    install_loader_version "$LOOKUP_VERSION"
fi

###############################################################################
# Download extra standalone Modrinth mods (layered on top of the modpack)
###############################################################################

if (( EXTRA_MOD_COUNT > 0 )); then
    log "Downloading ${EXTRA_MOD_COUNT} extra Modrinth mod(s)..."
    for _slug in "${!EXTRA_MOD_VERSIONS[@]}"; do
        _extra_url=$(curl_https -H "User-Agent: ${UA}" \
            -- "${MODRINTH_API}/version/${EXTRA_MOD_VERSIONS[$_slug]}" \
            | jq -r '.files[] | select(.primary == true) | .url')
        _extra_filename="${_extra_url##*/}"
        log "Extra mod: ${_slug} (${_extra_filename})"
        minecraft_curl_https -H "User-Agent: ${UA}" -o "${MODS_STAGE}/${_extra_filename}" -- "$_extra_url"
    done
fi

as_minecraft find "$MODS_STAGE" -type d -exec chmod 755 {} +
as_minecraft find "$MODS_STAGE" -type f -exec chmod 644 {} +

###############################################################################
# Stop service and atomically install staged content
###############################################################################

if as_minecraft test -e "$BACKUP_DIR" || as_minecraft test -L "$BACKUP_DIR"; then
    log "ERROR: Backup path already exists: $BACKUP_DIR"
    exit 1
fi
ROLLBACK_DIR=$(as_minecraft mktemp -d "$MINECRAFT_DIR/.rollback.XXXXXX")
STATE=$(systemctl show "$SERVICE" --property=ActiveState --value)
if [[ "$STATE" == active ]]; then
    log "Stopping ${SERVICE}..."
    systemctl stop "$SERVICE"
    SERVICE_WAS_RUNNING=true
    STATE=$(systemctl show "$SERVICE" --property=ActiveState --value)
fi
if [[ "$STATE" != inactive && "$STATE" != failed ]]; then
    log "ERROR: Refusing to change files while ${SERVICE} is $STATE."
    exit 1
fi
TRANSACTION=true
trap 'on_error "$LINENO" 143' INT TERM HUP
save_original mods
as_minecraft mv -T -- "$MODS_STAGE" "$MODS_DIR"
MODS_STAGE=""

if [[ -f "$ROOT_STAGE/overrides" ]]; then
    while IFS= read -r -d '' override_path; do
        as_minecraft cp -a -- "$override_path" "${MINECRAFT_DIR}/"
    done < "$ROOT_STAGE/overrides"
fi

if [[ -n "$INFRA_TMP" ]]; then
    if as_minecraft test -d "${INFRA_TMP}/libraries"; then
        save_original libraries
        as_minecraft mv -T -- "${INFRA_TMP}/libraries" "${MINECRAFT_DIR}/libraries"
    fi
    for _f in run.sh run.bat; do
        if as_minecraft test -f "${INFRA_TMP}/${_f}"; then
            save_original "$_f"
            as_minecraft cp --remove-destination -- "${INFRA_TMP}/${_f}" "${MINECRAFT_DIR}/${_f}"
        fi
    done
    if as_minecraft test -f "${INFRA_TMP}/run.sh"; then
        as_minecraft chmod +x "${MINECRAFT_DIR}/run.sh"
    fi
fi

###############################################################################
# Start service
###############################################################################

if [[ "$SERVICE_WAS_RUNNING" == true ]]; then
    log "Starting ${SERVICE}..."
    systemctl start "$SERVICE"
    verify_service_started
    log "${SERVICE} started."
elif systemctl cat "$SERVICE" &>/dev/null; then
    log "${SERVICE} was stopped before the update; leaving it stopped."
else
    log "${SERVICE} unit not installed yet; skipping start (Ansible will handle it)."
fi

###############################################################################
# Write version ID only after installation and service startup succeed
###############################################################################

EXCLUDES_TMP=$(as_minecraft mktemp "${MINECRAFT_DIR}/.current_excludes.XXXXXX")
printf '%s' "${EXCLUDE_CF_PROJECTS:-}" | as_minecraft tee "$EXCLUDES_TMP" >/dev/null
as_minecraft chmod 0644 "$EXCLUDES_TMP"

EXTRA_MODS_TMP=$(as_minecraft mktemp "${MINECRAFT_DIR}/.current_extra_mods.XXXXXX")
printf '%s' "$EXTRA_MODS_SIG" | as_minecraft tee "$EXTRA_MODS_TMP" >/dev/null
as_minecraft chmod 0644 "$EXTRA_MODS_TMP"

VERSION_TMP=$(as_minecraft mktemp "${MINECRAFT_DIR}/.current_version.XXXXXX")
printf '%s\n' "$LATEST_ID" | as_minecraft tee "$VERSION_TMP" >/dev/null
as_minecraft chmod 0644 "$VERSION_TMP"

for marker in .current_excludes .current_extra_mods .running_version .current_version; do
    save_original "$marker"
done
as_minecraft mv -T -- "$EXCLUDES_TMP" "$CURRENT_EXCLUDES_FILE"
as_minecraft mv -T -- "$EXTRA_MODS_TMP" "$CURRENT_EXTRA_MODS_FILE"
EXTRA_MODS_TMP=""
if [[ "$SERVICE_WAS_RUNNING" == true ]]; then
    record_running_version "$LATEST_ID"
else
    as_minecraft rm -f -- "$RUNNING_VERSION_FILE"
fi
as_minecraft mv -T -- "$VERSION_TMP" "$CURRENT_VERSION_FILE"
TRANSACTION=false
trap - INT TERM HUP
as_minecraft rm -rf -- "$ROLLBACK_DIR"

log "Pruning old backups (keeping latest 3)..."
mapfile -t OLD_BACKUPS < <(
    as_minecraft find "$MINECRAFT_DIR" -maxdepth 1 -type d -name 'mods.bak.*' -printf '%T@ %p\n' \
        | sort -rn | cut -d' ' -f2- | tail -n +4
)
for old in "${OLD_BACKUPS[@]}"; do
    log "Removing: ${old}"
    as_minecraft rm -rf -- "$old"
done

###############################################################################
# Success
###############################################################################

log "Update complete: ${PACK_NAME} is now ${LATEST_NAME} (${LATEST_ID})."
hermes_notify "✅ ${PACK_NAME} updated to ${LATEST_NAME}"

exit 0
