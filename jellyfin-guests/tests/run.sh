#!/bin/bash
# Runs guest_cleanup.php against a mock server. Needs php with curl.
cd "$(dirname "$0")" || exit 1
tmp=$(mktemp -d); port=18099
export MOCK_DELETES=$tmp/deletes GC_SETTINGS=$tmp/settings.json GC_LOG=$tmp/removed.log GC_SEERR_PORT=$port
export no_proxy=127.0.0.1
echo "{\"main\":{\"apiKey\":\"k\"},\"jellyfin\":{\"ip\":\"127.0.0.1\",\"port\":$port,\"apiKey\":\"k\"},\"radarr\":[{\"id\":0,\"hostname\":\"127.0.0.1\",\"port\":$port,\"apiKey\":\"k\"}],\"sonarr\":[{\"id\":0,\"hostname\":\"127.0.0.1\",\"port\":$port,\"apiKey\":\"k\"}]}" > "$GC_SETTINGS"
start() { php -S 127.0.0.1:$port mock.php >/dev/null 2>&1 & srv=$!; sleep 1; }
stop() { kill $srv; wait $srv 2>/dev/null; }
fail=0
check() { if [ "$2" == "$3" ]; then echo "ok   $1"; else echo "FAIL $1: got [$2], want [$3]"; fail=1; fi; }

start
out=$(GC_LIVE=0 php ../guest_cleanup.php); echo "$out"
check "dry run picks 1, 3 and 9" "$(grep -o 'would delete T[0-9]' <<<"$out" | grep -o '[0-9]' | xargs)" "1 3 9"
check "dry run deletes nothing" "$(cat "$MOCK_DELETES" 2>/dev/null)" ""
GC_LIVE=1 php ../guest_cleanup.php >/dev/null
check "live run deletes only those" "$(sort "$MOCK_DELETES" | xargs)" "/api/v1/media/1 /api/v1/media/3 /api/v1/media/9 /api/v3/movie/1?deleteFiles=true /api/v3/movie/3?deleteFiles=true /api/v3/series/9?deleteFiles=true"
check "live run logs three removals" "$(wc -l < "$GC_LOG" | xargs)" "3"
stop
export MOCK_EMPTY=1; start
check "no requests is a clean no-op" "$(GC_LIVE=1 php ../guest_cleanup.php)" "LIVE: 0 requested titles, 0 guest-only and downloaded. Seerr, Radarr, Sonarr and Jellyfin all answered."
stop
GC_LIVE=1 php ../guest_cleanup.php >/dev/null; check "Seerr down exits 1" "$?" "1"
rm -rf "$tmp"; exit $fail
