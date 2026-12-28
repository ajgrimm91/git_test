<?php
// Stand-in for Seerr, Radarr, Sonarr and Jellyfin, all on one port. See run.sh.
$p = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
$q = $_GET;
$ago = fn($d) => gmdate('Y-m-d\TH:i:s', time() - (int) ($d * 86400)) . '.1234567Z';
header('Content-Type: application/json');
if ($_SERVER['REQUEST_METHOD'] === 'DELETE') {
    file_put_contents(getenv('MOCK_DELETES'), $_SERVER['REQUEST_URI'] . "\n", FILE_APPEND);
    http_response_code(204);
    return;
}
// id => [type, requesters, asked days ago, added to arr days ago, arrived, [user => [finished, played days ago]]]
$t = [
    1 => ['movie', ['g'], 40, 40, 31, []],                                   // delete: unwatched 31d
    2 => ['movie', ['g'], 40, 40, 29, []],                                   // keep: 29d
    3 => ['movie', ['g'], 40, 40, 20, ['g' => [true, 8]]],                   // delete: finished 8d ago
    4 => ['movie', ['g'], 40, 40, 20, ['g' => [true, 6]]],                   // keep: finished 6d ago
    5 => ['movie', ['g', 'aj'], 90, 90, 80, []],                             // keep: AJ asked too
    6 => ['tv', ['g'], 60, 400, 50, []],                                     // keep: AJ already had it
    7 => ['tv', ['g'], 90, 90, 80, ['aj' => [false, 3]]],                    // keep: AJ is watching it
    8 => ['movie', ['g'], 40, 40, 38, ['g' => [true, 20], 'aj' => [false, 9]]], // keep: AJ partway through
    9 => ['tv', ['g'], 90, 90, 80, ['g' => [false, 31]]],                    // delete: abandoned
];
$perm = ['g' => 32, 'aj' => 2];
if ($p === '/api/v1/request') {
    $out = [];
    if (!getenv('MOCK_EMPTY')) foreach ($t as $id => $x) foreach ($x[1] as $u) {
        $out[] = ['createdAt' => $ago($x[2]), 'requestedBy' => ['permissions' => $perm[$u], 'jellyfinUserId' => $u, 'displayName' => $u],
            'media' => ['id' => $id, 'mediaType' => $x[0], 'tmdbId' => $id, 'tvdbId' => $id, 'status' => 5, 'serviceId' => 0,
                'externalServiceId' => $id, 'jellyfinMediaId' => (string) $id, 'mediaAddedAt' => $ago($x[4])]];
    }
    echo json_encode(['pageInfo' => ['results' => count($out)], 'results' => array_slice($out, $q['skip'], $q['take'])]);
} elseif (preg_match('~^/api/v3/(movie|series)/(\d+)$~', $p, $m)) {
    echo json_encode(['title' => "T$m[2]", 'tmdbId' => (int) $m[2], 'tvdbId' => (int) $m[2], 'added' => $ago($t[$m[2]][3])]);
} elseif ($p === '/api/v3/system/status') {
    echo '{"version":"1"}';
} elseif ($p === '/Users') {
    echo json_encode([['Id' => 'g'], ['Id' => 'aj']]);
} elseif ($p === '/Items') {
    $x = $t[$q['ids'] ?? $q['parentId']];
    $w = $x[5][$q['userId']] ?? null;
    echo json_encode(['Items' => [['DateCreated' => $ago($x[4]),
        'UserData' => ['Played' => $w[0] ?? false] + ($w ? ['LastPlayedDate' => $ago($w[1])] : [])]]]);
} else {
    http_response_code(404);
}
