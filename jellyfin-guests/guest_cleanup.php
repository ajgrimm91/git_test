#!/usr/bin/php
<?php
// guest_cleanup: removes movies and shows that only guests requested, once they are done with.
//   * 7 days after a guest who requested it finished it, or
//   * 30 days after it arrived or was last watched, if nobody finished it.
// Runs once a day as an Unraid User Script, then exits. No container, no extra packages.
// API keys are read from Seerr's own settings at run time, so none are stored here.

const LIVE = true;             // false = only report. true = really delete.
const WATCHED_DAYS = 7;
const UNWATCHED_DAYS = 30;
const MAX_DELETES = 10;        // per run, so a fault can't empty the library
const KEEP_USERS = [];         // Seerr names to treat as household, not guests

const ADMIN = 2;               // Seerr permission bit
const DAY = 86400;

$settingsFile = getenv('GC_SETTINGS') ?: '/mnt/user/appdata/seerr/settings.json';
$logFile = getenv('GC_LOG') ?: '/boot/config/plugins/user.scripts/scripts/guest_cleanup/removed.log';
$live = getenv('GC_LIVE') !== false ? getenv('GC_LIVE') === '1' : LIVE;

function call(array $svc, string $path, array $query = [], string $method = 'GET') {
    $ch = curl_init($svc['url'] . $path . ($query ? '?' . http_build_query($query) : ''));
    curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 30,
        CURLOPT_CUSTOMREQUEST => $method, CURLOPT_HTTPHEADER => [$svc['auth'], 'Accept: application/json']]);
    $body = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    if ($body === false || $code < 200 || $code > 299) {
        throw new RuntimeException("$method {$svc['name']}$path failed (" . ($code ?: curl_error($ch)) . ')');
    }
    if ($method !== 'GET') return null;
    $data = json_decode($body, true);
    if (!is_array($data)) throw new RuntimeException("{$svc['name']}$path returned something that isn't JSON");
    return $data;
}

function service(string $name, string $host, $port, string $prefix, string $auth): array {
    return ['name' => $name, 'url' => 'http://' . address($host) . ":$port$prefix", 'auth' => $auth];
}

// Seerr knows Radarr and Sonarr by container name, which only resolves inside Docker.
function address(string $host): string {
    if (filter_var($host, FILTER_VALIDATE_IP)) return $host;
    $format = '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}';
    $ip = strtok(trim((string) shell_exec('docker inspect -f ' . escapeshellarg($format) . ' ' . escapeshellarg($host) . ' 2>/dev/null')), ' ');
    if (!filter_var($ip, FILTER_VALIDATE_IP)) throw new RuntimeException("can't find the address of container $host");
    return $ip;
}

function when($s): ?int {
    return $s ? (strtotime(preg_replace('/\.\d+/', '', $s)) ?: null) : null;
}

function isGuest(array $request): bool {
    $u = $request['requestedBy'] ?? [];
    if (!isset($u['permissions'], $u['jellyfinUserId'])) return false;   // unsure means keep
    $name = $u['jellyfinUsername'] ?? $u['displayName'] ?? '';
    return !($u['permissions'] & ADMIN) && !in_array(strtolower($name), array_map('strtolower', KEEP_USERS), true);
}

// What one Jellyfin user has done with the title. null = they can't see it.
function watchState(array $jf, string $userId, array $media): ?array {
    $query = $media['mediaType'] === 'movie'
        ? ['ids' => $media['jellyfinMediaId']]
        : ['parentId' => $media['jellyfinMediaId'], 'recursive' => 'true', 'includeItemTypes' => 'Episode', 'isMissing' => 'false'];
    $items = call($jf, '/Items', $query + ['userId' => $userId, 'fields' => 'DateCreated'])['Items'];
    if (!$items) return null;
    $state = ['finished' => true, 'played' => null, 'arrived' => null];
    foreach ($items as $i) {
        $state['finished'] = $state['finished'] && !empty($i['UserData']['Played']);
        $state['played'] = max($state['played'], when($i['UserData']['LastPlayedDate'] ?? null));
        $state['arrived'] = max($state['arrived'], when($i['DateCreated'] ?? null));
    }
    return $state;
}

// Returns [delete?, reason]. $states is keyed by Jellyfin user id and covers everyone, not just guests.
function decide(?int $arrived, array $states, array $requesters, int $now): array {
    $played = $arrived;
    $guestDone = false;
    $othersWatching = false;
    foreach ($states as $id => $s) {
        $played = max($played, $s['played']);
        if ($s['finished'] && $s['played'] && in_array($id, $requesters, true)) $guestDone = true;
        if (!$s['finished'] && $s['played'] && $now - $s['played'] < UNWATCHED_DAYS * DAY) $othersWatching = true;
    }
    if (!$played) return [false, 'no dates known'];
    $quiet = intdiv($now - $played, DAY);
    $limit = $guestDone && !$othersWatching ? WATCHED_DAYS : UNWATCHED_DAYS;
    return [$quiet >= $limit, ($guestDone ? 'finished' : 'not finished') . ", quiet for $quiet of $limit days"];
}

function notifyAj(string $subject, string $text, string $level): void {
    $bin = '/usr/local/emhttp/webGui/scripts/notify';
    if (is_executable($bin)) {
        exec(implode(' ', array_map('escapeshellarg', [$bin, '-e', 'guest_cleanup', '-s', $subject, '-d', $text, '-i', $level])));
    }
}

function run(string $settingsFile, string $logFile, bool $live): void {
    $cfg = json_decode((string) @file_get_contents($settingsFile), true);
    if (!$cfg) throw new RuntimeException("can't read $settingsFile");
    $seerr = service('seerr', '127.0.0.1', getenv('GC_SEERR_PORT') ?: 5055, '/api/v1', 'X-Api-Key: ' . $cfg['main']['apiKey']);

    $byMedia = [];
    $skip = 0;
    do {
        $page = call($seerr, '/request', ['take' => 100, 'skip' => $skip, 'filter' => 'all', 'sort' => 'added']);
        foreach ($page['results'] as $r) $byMedia[$r['media']['id']][] = $r;
        $skip += 100;
    } while ($skip < $page['pageInfo']['results']);

    // Check every connection on every run, so a broken one is noticed before it's needed.
    $jf = service('jellyfin', $cfg['jellyfin']['ip'], $cfg['jellyfin']['port'], rtrim($cfg['jellyfin']['urlBase'] ?? '', '/'),
        'Authorization: MediaBrowser Token="' . $cfg['jellyfin']['apiKey'] . '"');
    $users = array_column(call($jf, '/Users'), 'Id');
    $arrs = [];
    foreach (['radarr', 'sonarr'] as $kind) {
        foreach ($cfg[$kind] as $s) {
            $arrs[$kind][$s['id']] = service($kind, $s['hostname'], $s['port'], rtrim($s['baseUrl'] ?? '', '/') . '/api/v3', 'X-Api-Key: ' . $s['apiKey']);
            call($arrs[$kind][$s['id']], '/system/status');
        }
    }

    // Only titles that every requester is a guest for, and that have arrived (4 = partly, 5 = fully).
    $todo = array_filter($byMedia, fn($reqs) => count(array_filter($reqs, 'isGuest')) === count($reqs)
        && in_array($reqs[0]['media']['status'] ?? 0, [4, 5], true));
    echo $live ? 'LIVE' : 'DRY RUN', ': ', count($byMedia), ' requested titles, ', count($todo), " guest-only and downloaded. Seerr, Radarr, Sonarr and Jellyfin all answered.\n";
    $deleted = 0;

    foreach ($todo as $reqs) {
        $media = $reqs[0]['media'];
        $label = "{$media['mediaType']} tmdb:{$media['tmdbId']}";
        try {
            $kind = $media['mediaType'] === 'movie' ? 'radarr' : 'sonarr';
            $path = $kind === 'radarr' ? '/movie/' : '/series/';
            $arr = $arrs[$kind][$media['serviceId'] ?? -1] ?? null;
            if (!$arr || empty($media['externalServiceId']) || empty($media['jellyfinMediaId'])) {
                echo "keep $label: not fully linked to $kind and Jellyfin\n";
                continue;
            }
            $item = call($arr, $path . $media['externalServiceId']);
            $label = $item['title'] ?? $label;
            $idKey = $kind === 'radarr' ? 'tmdbId' : 'tvdbId';
            if (empty($media[$idKey]) || ($item[$idKey] ?? null) !== $media[$idKey]) {
                echo "keep $label: $kind entry doesn't match the request\n";
                continue;
            }
            // A guest can ask for more seasons of a show AJ already had. Never touch those.
            $asked = array_map(fn($r) => when($r['createdAt'] ?? null), $reqs);
            $added = when($item['added'] ?? null);
            if (!$added || in_array(null, $asked, true) || $added < min($asked) - 600) {
                echo "keep $label: was in the library before a guest asked\n";
                continue;
            }
            $states = [];
            foreach ($users as $id) {
                if ($s = watchState($jf, $id, $media)) $states[$id] = $s;
            }
            if (!$states) {
                echo "keep $label: not found in Jellyfin\n";
                continue;
            }
            $arrived = max(when($media['mediaAddedAt'] ?? null), ...array_column($states, 'arrived'));
            $requesters = array_map(fn($r) => $r['requestedBy']['jellyfinUserId'], $reqs);
            [$delete, $why] = decide($arrived, $states, $requesters, time());
            if (!$delete) {
                echo "keep $label: $why\n";
                continue;
            }
            if ($deleted >= MAX_DELETES) {
                echo "wait $label: $why, but this run already hit its limit of " . MAX_DELETES . "\n";
                continue;
            }
            $deleted++;
            if (!$live) {
                echo "would delete $label: $why\n";
                continue;
            }
            call($arr, $path . $media['externalServiceId'], ['deleteFiles' => 'true'], 'DELETE');
            file_put_contents($logFile, date('Y-m-d') . "\t$label\t$why\n", FILE_APPEND);
            echo "deleted $label: $why\n";
            notifyAj('Guest title removed', "$label ($why)", 'normal');
            call($seerr, '/media/' . $media['id'], [], 'DELETE');   // lets guests request it again
        } catch (RuntimeException $e) {
            echo "keep $label: {$e->getMessage()}\n";
        }
    }
}

proc_nice(19);
try {
    run($settingsFile, $logFile, $live);
} catch (Throwable $e) {
    echo 'FAILED: ', $e->getMessage(), "\n";
    notifyAj('Guest cleanup failed', $e->getMessage(), 'warning');
    exit(1);
}
