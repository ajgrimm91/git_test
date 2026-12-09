#!/bin/bash
# Tests for orthanc-updater with a fake docker. Run: bash tests/run-tests.sh
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$HERE/.."
PASS=0; FAIL=0
ok(){ if eval "$2"; then PASS=$((PASS+1)); else FAIL=$((FAIL+1)); echo "FAIL: $1"; fi; }

# ---- unit: version_jump / decide ----
SOAK_DAYS=3
# shellcheck disable=SC1091
source "$ROOT/orthanc-updater" __lib
ok "patch jump"        '[[ $(version_jump 10.11.2 10.11.5) == patch ]]'
ok "minor jump"        '[[ $(version_jump 10.11.2 10.12.0) == bigger ]]'
ok "v prefix"          '[[ $(version_jump v4.39.1 v4.39.4) == patch ]]'
ok "unknown"           '[[ $(version_jump "" 1.0) == unknown ]]'
ok "auto soaking"      '[[ $(decide auto patch 1 0 0) == wait-soak ]]'
ok "auto ready"        '[[ $(decide auto bigger 5 0 0) == apply ]]'
ok "patch tier minor"  '[[ $(decide patch bigger 9 0 0) == needs-approval ]]'
ok "patch tier patch"  '[[ $(decide patch patch 4 0 0) == apply ]]'
ok "patch approved"    '[[ $(decide patch bigger 0 1 0) == apply ]]'
ok "ask unapproved"    '[[ $(decide ask patch 30 0 0) == needs-approval ]]'
ok "ask approved"      '[[ $(decide ask patch 0 1 0) == apply ]]'
ok "held wins"         '[[ $(decide auto patch 30 1 1) == held ]]'
ok "report"            '[[ $(decide report patch 30 0 0) == report-only ]]'

# ---- integration with fake docker ----
setup(){
  T=$(mktemp -d); export FAKE="$T/fake"; mkdir -p "$FAKE"/{containers,images,tags,remote} "$T/conf" "$T/mnt/user/appdata"
  export ORTHANC_UPDATER_CONF="$T/conf" PATH="$HERE/bin:$PATH" DOCKER="$HERE/bin/docker" DOCKER_SCRIPTS="$HERE/bin" \
         UNRAID_NOTIFY=/nonexistent SLEEP=true HEALTH_STABLE=10 HEALTH_TIMEOUT=30 \
         STATE_DIR="$T/state" BACKUP_DIR="$T/backups" APPDATA_RE="^$T/mnt/user/appdata/" NOW=$(date +%s) MODE=live
  : > "$T/conf/apps.conf"
}
img(){ mkdir -p "$FAKE/images/$1"; echo "$2" > "$FAKE/images/$1/created"; [[ -n "${3:-}" ]] && echo "$3" > "$FAKE/images/$1/version"; }
app(){ # name tier ref cur_id remote_id
  local d="$FAKE/containers/$1" e; e=$(echo "$3" | tr '/:' '__'); mkdir -p "$d"
  echo "$3" > "$d/ref"; echo "$4" > "$d/image"; echo running > "$d/status"
  echo "$4" > "$FAKE/tags/$e"; echo "$5" > "$FAKE/remote/$e"
  mkdir -p "$T/mnt/user/appdata/$1"; echo "v1-data" > "$T/mnt/user/appdata/$1/db"; echo "$T/mnt/user/appdata/$1" > "$d/mounts"
  echo "$1 $2 -" >> "$T/conf/apps.conf"
}
OLD=$(date -u -d '10 days ago' +%FT%TZ); NEW=$(date -u -d '1 day ago' +%FT%TZ)
U="$ROOT/orthanc-updater"

# 1. auto app with an old-enough release is updated, backed up
setup; img sha256:aaa "$OLD" 1.0.0; img sha256:bbb "$OLD" 1.0.1; app sonarr auto org/sonarr:latest sha256:aaa sha256:bbb
bash "$U" run >/dev/null
ok "auto updated"          '[[ $(cat $FAKE/containers/sonarr/image) == sha256:bbb ]]'
ok "backup made"           'ls $BACKUP_DIR/sonarr/*/appdata.tgz >/dev/null 2>&1'
ok "rollback image tagged" 'ls $FAKE/tags/ | grep -q "orthanc-updater-rollback_sonarr"'
ok "status json updated"   '[[ $(jq -r ".apps[0].action" $STATE_DIR/status.json) == updated ]]'

# 2. fresh release waits for soak
setup; img sha256:aaa "$OLD" 1.0.0; img sha256:ccc "$NEW" 1.0.1; app radarr auto org/radarr:latest sha256:aaa sha256:ccc
bash "$U" run >/dev/null
ok "soak respected"        '[[ $(cat $FAKE/containers/radarr/image) == sha256:aaa ]]'
ok "soak status"           '[[ $(jq -r ".apps[0].action" $STATE_DIR/status.json) == wait-soak ]]'

# 3. ask tier: needs approval, then approve, then applies
setup; img sha256:aaa "$OLD" 2.0.0; img sha256:ddd "$NEW" 2.1.0; app immich ask org/immich:release sha256:aaa sha256:ddd
bash "$U" run >/dev/null
ok "ask not applied"       '[[ $(cat $FAKE/containers/immich/image) == sha256:aaa ]]'
ok "ask needs approval"    '[[ $(jq -r ".apps[0].action" $STATE_DIR/status.json) == needs-approval ]]'
bash "$U" approve immich >/dev/null
bash "$U" run >/dev/null
ok "approved applied"      '[[ $(cat $FAKE/containers/immich/image) == sha256:ddd ]]'
ok "approval consumed"     '[[ ! -f $STATE_DIR/immich/approved ]]'

# 4. broken update rolls back image and data, holds app, stops later updates
setup; img sha256:aaa "$OLD" 1.0.0; img sha256:eee "$OLD" 1.0.1
app Seerr auto org/seerr:latest sha256:aaa sha256:eee; app bazarr auto org/bazarr:latest sha256:aaa sha256:eee
echo "v1-data" > "$T/mnt/user/appdata/Seerr/db"
# simulate the new version also corrupting data: done by FAKE_BREAK making container exit
FAKE_BREAK=Seerr bash "$U" run >/dev/null
ok "rolled back image"     '[[ $(cat $FAKE/containers/Seerr/image) == sha256:aaa ]]'
ok "running again"         '[[ $(cat $FAKE/containers/Seerr/status) == running ]]'
ok "data restored"         '[[ $(cat $T/mnt/user/appdata/Seerr/db) == v1-data ]]'
ok "held"                  '[[ -n $(cat $STATE_DIR/Seerr/held) ]]'
ok "later app not updated" '[[ $(cat $FAKE/containers/bazarr/image) == sha256:aaa ]]'
ok "rolled-back in status" '[[ $(jq -r ".apps[0].action" $STATE_DIR/status.json) == rolled-back ]]'
bash "$U" run >/dev/null
ok "held stays held"       '[[ $(jq -r ".apps[] | select(.name==\"Seerr\") | .action" $STATE_DIR/status.json) == held ]]'

# 5. dry-run changes nothing
setup; export MODE=dry-run; img sha256:aaa "$OLD" 1.0.0; img sha256:bbb "$OLD" 1.0.1; app prowlarr auto org/prowlarr:latest sha256:aaa sha256:bbb
bash "$U" run >/dev/null
ok "dry-run no change"     '[[ $(cat $FAKE/containers/prowlarr/image) == sha256:aaa ]]'
ok "dry-run no stop"       '! grep -q "docker stop" $FAKE/calls'
ok "dry-run reported"      '[[ $(jq -r ".apps[0].action" $STATE_DIR/status.json) == would-update ]]'
export MODE=live

# 6. patch tier: minor bump needs approval
setup; img sha256:aaa "$OLD" 12.4.0; img sha256:fff "$OLD" 12.5.0; app jellyfin patch jellyfin/jellyfin:latest sha256:aaa sha256:fff
bash "$U" run >/dev/null
ok "jellyfin minor asks"   '[[ $(jq -r ".apps[0].action" $STATE_DIR/status.json) == needs-approval ]]'

# 7. hermes-gate allows only its commands
setup; export ORTHANC_UPDATER_BIN="$U"
ok "gate denies shell"     '! SSH_ORIGINAL_COMMAND="bash -i" bash "$ROOT/hermes-gate" 2>/dev/null'
ok "gate denies run"       '! SSH_ORIGINAL_COMMAND="run" bash "$ROOT/hermes-gate" 2>/dev/null'
ok "gate denies inject"    '! SSH_ORIGINAL_COMMAND="approve x;rm" bash "$ROOT/hermes-gate" 2>/dev/null'
ok "gate denies extra arg" '! SSH_ORIGINAL_COMMAND="approve a b" bash "$ROOT/hermes-gate" 2>/dev/null'
ok "gate allows status"    'SSH_ORIGINAL_COMMAND="status" bash "$ROOT/hermes-gate" >/dev/null'
ok "approve unknown app"   '! SSH_ORIGINAL_COMMAND="approve nosuch" bash "$ROOT/hermes-gate" 2>/dev/null'

echo "passed $PASS, failed $FAIL"; [[ $FAIL == 0 ]]
