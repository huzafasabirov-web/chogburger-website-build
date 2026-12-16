<?php
// Site content that the owner edits in the admin panel: the menu (menu.json) and the restaurant settings
// (restaurant.json), kept as numbered versions in cg_site_log. Saving a version rebuilds index.html from
// api/site/template.html, exactly as build.py does, and the bot fetches the same data through bot.php.
// Dishes are addressed by position (category number, dish number) in the website's order links, so a
// version never loses a category or a dish: "deleting" one marks it hidden, and new ones go at the end.
declare(strict_types=1);
require_once __DIR__ . '/_lib.php';

const SITE_DIR = __DIR__ . '/site';
const SITE_MAX_BYTES = 400000;
const SITE_KEEP_VERSIONS = 200;

function site_root(): string {
    return rtrim((string)(cfg()['site_root'] ?? dirname(__DIR__)), '/');
}

function site_tables(): void {
    static $done = false;
    if ($done) return;
    db()->exec('CREATE TABLE IF NOT EXISTS cg_site_log (rev INT PRIMARY KEY, data MEDIUMTEXT NOT NULL, created INT NOT NULL, tg_id BIGINT NOT NULL, note VARCHAR(200) NOT NULL)');
    db()->exec('CREATE TABLE IF NOT EXISTS cg_kv (k VARCHAR(40) PRIMARY KEY, v TEXT NOT NULL)');
    $done = true;
}

// JSON for the database, with \u escapes: plain ASCII reads back the same whatever charset the database and
// connection use (emoji such as 🌭 would otherwise need utf8mb4).
function db_json($v): string {
    return json_encode($v, JSON_THROW_ON_ERROR);
}

function kv_get(string $k): ?array {
    site_tables();
    $st = db()->prepare('SELECT v FROM cg_kv WHERE k = ?');
    $st->execute([$k]);
    $v = $st->fetchColumn();
    return $v === false ? null : (json_decode((string)$v, true) ?: null);
}

function kv_set(string $k, array $v): void {
    site_tables();
    $j = db_json($v);
    $up = db()->prepare('UPDATE cg_kv SET v = ? WHERE k = ?');
    $up->execute([$j, $k]);
    if ($up->rowCount() === 0 && kv_get($k) === null) {
        db()->prepare('INSERT INTO cg_kv (k, v) VALUES (?, ?)')->execute([$k, $j]);
    }
}

function read_json_file(string $path): array {
    $raw = @file_get_contents($path);
    $d = $raw === false ? null : json_decode($raw, true);
    if (!is_array($d)) throw new RuntimeException('missing or broken ' . basename($path));
    return $d;
}

// The newest version; the first time, the files uploaded with the site (api/site/*.json) become version 1.
function site_current(): array {
    site_tables();
    $row = db()->query('SELECT rev, data, created, tg_id FROM cg_site_log ORDER BY rev DESC LIMIT 1')->fetch();
    if ($row) {
        return ['rev' => (int)$row['rev'], 'data' => json_decode($row['data'], true), 'created' => (int)$row['created'], 'tg_id' => (int)$row['tg_id']];
    }
    $data = ['restaurant' => read_json_file(SITE_DIR . '/restaurant.json'), 'menu' => read_json_file(SITE_DIR . '/menu.json')];
    $err = site_check($data);
    if ($err) throw new RuntimeException('api/site files: ' . $err);
    try {
        db()->prepare('INSERT INTO cg_site_log (rev, data, created, tg_id, note) VALUES (1, ?, ?, 0, ?)')
            ->execute([db_json($data), time(), 'start']);
    } catch (PDOException $e) { /* another request seeded it first */ }
    $row = db()->query('SELECT rev, data, created, tg_id FROM cg_site_log ORDER BY rev DESC LIMIT 1')->fetch();
    if (!$row) throw new RuntimeException('could not store the first version');
    return ['rev' => (int)$row['rev'], 'data' => json_decode($row['data'], true), 'created' => (int)$row['created'], 'tg_id' => (int)$row['tg_id']];
}

function site_version(int $rev): ?array {
    site_tables();
    $st = db()->prepare('SELECT data FROM cg_site_log WHERE rev = ?');
    $st->execute([$rev]);
    $d = $st->fetchColumn();
    return $d === false ? null : json_decode((string)$d, true);
}

function site_history(int $n = 30): array {
    site_tables();
    $st = db()->prepare('SELECT l.rev, l.created, l.tg_id, l.note, u.name, u.phone FROM cg_site_log l LEFT JOIN cg_users u ON u.tg_id = l.tg_id ORDER BY l.rev DESC LIMIT ' . max(1, min(100, $n)));
    $st->execute();
    return array_map(fn($r) => ['rev' => (int)$r['rev'], 'created' => (int)$r['created'], 'note' => (string)$r['note'],
        'by' => (int)$r['tg_id'] === 0 ? '' : trim((string)($r['name'] ?: $r['phone'] ?: ''))], $st->fetchAll());
}

// Old positions must survive: categories and dishes that a version drops come back hidden at the same place.
function site_keep_positions(array $new, array $cur): array {
    $nc = $new['menu']['categories'] ?? [];
    foreach (($cur['menu']['categories'] ?? []) as $ci => $c) {
        if (!isset($nc[$ci])) { $c['hidden'] = true; $nc[$ci] = $c; continue; }
        foreach (($c['items'] ?? []) as $ii => $it) {
            if (!isset($nc[$ci]['items'][$ii])) { $it['hidden'] = true; $nc[$ci]['items'][$ii] = $it; }
        }
        $nc[$ci]['items'] = array_values($nc[$ci]['items']);
    }
    $new['menu']['categories'] = array_values($nc);
    return $new;
}

function is_list_of($v, callable $f): bool {
    if (!is_array($v) || ($v && array_keys($v) !== range(0, count($v) - 1))) return false;
    foreach ($v as $x) if (!$f($x)) return false;
    return true;
}

function is_text($v, int $max = 200, bool $empty = false): bool {
    if (is_string($v)) return ($empty || trim($v) !== '') && mb_strlen($v) <= $max;
    if (!is_array($v) || !$v) return false;
    foreach ($v as $k => $x) {
        if (!in_array($k, ['uz', 'ru', 'en'], true) || !is_string($x) || mb_strlen($x) > $max) return false;
    }
    return $empty || trim((string)($v['uz'] ?? reset($v))) !== '';
}

function valid_span($s, bool $empty = false): bool {
    if ($s === '' || $s === null) return $empty;
    if (!is_string($s)) return false;
    if (in_array($s, ['24h', '24/7'], true)) return true;
    return (bool)preg_match('/^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$/', $s);
}

// The same rules as build.py and the bot's Shop._check(), plus sizes. Returns an error text, or '' when fine.
function site_check(array $d): string {
    $m = $d['menu'] ?? null; $r = $d['restaurant'] ?? null;
    if (!is_array($m) || !is_array($r)) return 'menu and restaurant are required';
    $ing = $m['ingredients'] ?? null;
    if (!is_array($ing)) return 'ingredients list is missing';
    foreach ($ing as $k => $x) {
        if (!is_string($k) || !preg_match('/^[a-z0-9_]{1,30}$/', $k)) return "ingredient key '$k' may only use a-z, 0-9 and _";
        if (!is_array($x) || !is_text(array_diff_key($x, ['fixed' => 1]), 60)) return "ingredient '$k' needs a name";
    }
    $cats = $m['categories'] ?? null;
    if (!is_list_of($cats, 'is_array') || count($cats) < 1 || count($cats) > 36) return 'the menu needs between 1 and 36 categories';
    $total = 0;
    foreach ($cats as $c) {
        if (!is_text($c['names'] ?? null, 60)) return 'every category needs a name';
        $items = $c['items'] ?? null;
        if (!is_list_of($items, 'is_array') || count($items) < 1 || count($items) > 36) return 'every category needs between 1 and 36 dishes';
        $total += count($items);
        foreach ($items as $it) {
            if (!is_text($it['name'] ?? null, 80)) return 'every dish needs a name';
            $p = $it['price'] ?? 0;
            if (!is_int($p) || $p < 0 || $p > 100000000) return 'price must be a whole number (0 = price at the branch)';
            $il = $it['ing'] ?? [];
            if (!is_list_of($il, 'is_string') || count($il) > 26) return 'a dish has at most 26 ingredients';
            foreach ($il as $k) if (!isset($ing[$k])) return "ingredient '$k' is missing from the ingredients list";
            if (isset($it['ing_text']) && !is_text($it['ing_text'], 200, true)) return 'ingredients text is too long';
        }
    }
    if ($total > 100) return 'the menu has more than 100 dishes';
    if (!is_text($r['name'] ?? null, 60) || !is_string($r['name'])) return 'restaurant name is required';
    if (!preg_match('/^@?[A-Za-z0-9_]{5,32}$/', (string)($r['bot_username'] ?? ''))) return 'bot username is required';
    $br = $r['branches'] ?? null;
    if (!is_list_of($br, 'is_array') || !$br) return 'at least one branch is required';
    $keys = [];
    foreach ($br as $b) {
        $k = (string)($b['key'] ?? '');
        if (!preg_match('/^[a-z0-9_]{1,30}$/', $k) || isset($keys[$k])) return "branch key '$k' must be unique and use a-z, 0-9 and _";
        $keys[$k] = 1;
        if (!is_text($b['name'] ?? null, 60)) return 'every branch needs a name';
        if (!preg_match('/^\+?[\d ()-]{9,20}$/', (string)($b['phone'] ?? ''))) return 'every branch needs a phone number';
        if (!valid_span($b['hours'] ?? '')) return 'opening hours look like 10:00-03:00';
        if (!valid_span($b['delivery_hours'] ?? '', true)) return 'delivery hours look like 12:00-02:00 (or empty)';
    }
    foreach (['slogan' => 120, 'trademark' => 40] as $k => $n) if (isset($r[$k]) && !is_text($r[$k], $n, true)) return "$k is too long";
    if (isset($r['instagram']) && !preg_match('/^[A-Za-z0-9._]{0,30}$/', (string)$r['instagram'])) return 'instagram is a user name such as chogburger';
    if (isset($r['seo']) && (!is_array($r['seo']) || !is_text($r['seo']['title'] ?? '', 120, true) || !is_text($r['seo']['description'] ?? '', 300, true))) return 'the Google title or description is too long';
    if (isset($r['pitch']) && !is_string($r['pitch']) && !(is_array($r['pitch']) && array_filter($r['pitch'], fn($v) => !is_list_of($v, fn($s) => is_string($s) && mb_strlen($s) <= 300)) === [])) return 'the hero text is too long';
    if (isset($r['loyalty']) && $r['loyalty'] !== null) {
        foreach (['min_order', 'stamps', 'discount', 'redeem_min'] as $k) {
            $v = $r['loyalty'][$k] ?? null;
            if (!is_int($v) || $v < 0 || $v > 100000000) return 'loyalty numbers must be whole numbers';
        }
        if ($r['loyalty']['stamps'] < 1 || $r['loyalty']['stamps'] > 10) return 'stamps must be between 1 and 10';
    }
    if (strlen(json_encode($d, JSON_UNESCAPED_UNICODE)) > SITE_MAX_BYTES) return 'too much data';
    return '';
}

// ---- index.html: a line-for-line port of build.py ----
function py_json($v): string {
    return str_replace('</', '<\\/', json_encode($v, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_LINE_TERMINATORS | JSON_PRESERVE_ZERO_FRACTION));
}
function py_escape(string $s): string {
    return str_replace(['&', '<', '>', '"', "'"], ['&amp;', '&lt;', '&gt;', '&quot;', '&#x27;'], $s);
}
function py_loc($v, string $lg = 'uz') {
    if (!is_array($v)) return $v;
    $x = $v[$lg] ?? null;
    return ($x !== null && $x !== '') ? $x : reset($v);
}
function obj($v) { return is_array($v) && $v === [] ? new stdClass() : $v; }

function site_render(array $d, string $tpl): string {
    $m = $d['menu']; $r = $d['restaurant'];
    $flags = function (array $x): array { $f = []; foreach (['hidden', 'off'] as $k) if (!empty($x[$k])) $f[$k] = true; return $f; };
    $cats = [];
    foreach ($m['categories'] as $c) {
        $items = [];
        foreach ($c['items'] as $it) {
            $items[] = ['name' => $it['name'], 'price' => $it['price'] ?? 0, 'emoji' => $it['emoji'] ?? ($c['emoji'] ?? ''), 'ing' => $it['ing'] ?? []] + $flags($it);
        }
        $cats[] = ['key' => $c['key'] ?? '', 'names' => $c['names'], 'emoji' => $c['emoji'] ?? '🍽'] + $flags($c) + ['items' => $items];
    }
    $v9 = (bool)($r['bot_v9'] ?? true);
    $branches = [];
    foreach ($r['branches'] as $b) {
        $branches[] = ['key' => $b['key'], 'name' => $b['name'], 'phone' => $b['phone'], 'hours' => $b['hours'] ?? '10:00-22:00',
            'delivery_hours' => $b['delivery_hours'] ?? '', 'lat' => $b['lat'] ?? null, 'lon' => $b['lon'] ?? null];
    }
    $shop = ['name' => $r['name'], 'slogan' => $r['slogan'] ?? '', 'trademark' => $r['trademark'] ?? '', 'pitch' => $r['pitch'] ?? '',
        'bot' => ltrim($r['bot_username'], '@'), 'instagram' => $r['instagram'] ?? '', 'tz' => $r['timezone'] ?? 'Asia/Tashkent',
        'langs' => $r['languages'] ?? ['uz', 'ru', 'en'], 'loyalty' => $v9 ? ($r['loyalty'] ?? null) : null,
        'mods' => $v9 && (bool)($r['remove_ingredients'] ?? true), 'branches' => $branches];
    $graph = [];
    foreach ($r['branches'] as $b) {
        $span = $b['hours'] ?? '';
        $g = ['@type' => 'FastFoodRestaurant', 'name' => $r['name'] . ' — ' . py_loc($b['name']),
            'telephone' => '+' . preg_replace('/\D/', '', $b['phone']),
            'openingHours' => in_array($span, ['24h', '24/7'], true) ? 'Mo-Su 00:00-23:59' : 'Mo-Su ' . $span,
            'servesCuisine' => 'Fast food', 'paymentAccepted' => 'Cash'];
        if (($b['lat'] ?? null) !== null) $g['geo'] = ['@type' => 'GeoCoordinates', 'latitude' => $b['lat'], 'longitude' => $b['lon'] ?? null];
        if (!empty($r['site_url'])) $g['url'] = $r['site_url'];
        if (!empty($r['instagram'])) $g['sameAs'] = ['https://www.instagram.com/' . $r['instagram'] . '/'];
        $graph[] = $g;
    }
    $ld = ['@context' => 'https://schema.org', '@graph' => $graph];
    $seo = $r['seo'] ?? [];
    $ingr = [];
    foreach ($m['ingredients'] as $k => $x) $ingr[$k] = $x;
    $once = ['__MENU__' => py_json($cats), '__ING__' => py_json(obj($ingr)), '__SHOP__' => py_json($shop), '__LDJSON__' => py_json($ld)];
    $many = ['__TITLE__' => py_escape((string)($seo['title'] ?? $r['name'])), '__DESC__' => py_escape((string)($seo['description'] ?? $r['name'])),
        '__NAME__' => py_escape((string)$r['name'])];
    foreach ($once as $k => $v) {
        if (substr_count($tpl, $k) !== 1) throw new RuntimeException("$k must appear exactly once in the template");
        $tpl = str_replace($k, $v, $tpl);
    }
    foreach ($many as $k => $v) {
        if (strpos($tpl, $k) === false) throw new RuntimeException("$k is missing from the template");
        $tpl = str_replace($k, $v, $tpl);
    }
    return $tpl;
}

// Writes index.html next to the api folder (a temporary file renamed over the old one, so visitors never get half a page).
function site_publish(array $data): void {
    $tpl = @file_get_contents(SITE_DIR . '/template.html');
    if ($tpl === false) throw new RuntimeException('api/site/template.html is missing');
    $html = site_render($data, $tpl);
    $dst = site_root() . '/index.html';
    $tmp = $dst . '.tmp-' . bin2hex(random_bytes(4));
    if (@file_put_contents($tmp, $html) !== strlen($html) || !@rename($tmp, $dst)) {
        @unlink($tmp);
        throw new RuntimeException('could not write index.html');
    }
}

// Saves a new version and publishes it. $base: the version the editor started from (0 = skip the check).
// Returns the new rev; throws RangeException on a conflict and InvalidArgumentException on bad data.
function site_save(array $data, int $tg, string $note, int $base = 0): int {
    $cur = site_current();
    if ($base && $base !== $cur['rev']) throw new RangeException('conflict');
    $data = ['restaurant' => $data['restaurant'] ?? null, 'menu' => $data['menu'] ?? null];
    if (!is_array($data['restaurant']) || !is_array($data['menu'])) throw new InvalidArgumentException('menu and restaurant are required');
    $data = site_keep_positions($data, $cur['data']);
    $err = site_check($data);
    if ($err) throw new InvalidArgumentException($err);
    site_render($data, (string)@file_get_contents(SITE_DIR . '/template.html'));   // fails before anything is stored
    $rev = $cur['rev'] + 1;
    try {
        db()->prepare('INSERT INTO cg_site_log (rev, data, created, tg_id, note) VALUES (?, ?, ?, ?, ?)')
            ->execute([$rev, db_json($data), time(), $tg, mb_substr($note, 0, 200)]);
    } catch (PDOException $e) {
        if ((string)$e->getCode() === '23000') throw new RangeException('conflict');   // another save took this number first
        throw $e;
    }
    db()->prepare('DELETE FROM cg_site_log WHERE rev <= ? AND rev > 1')->execute([$rev - SITE_KEEP_VERSIONS]);
    site_publish($data);
    return $rev;
}
