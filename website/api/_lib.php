<?php
// Shared helpers for the Cho'g' Burger account API. Never prints anything by itself.
declare(strict_types=1);

const LOGIN_TTL = 900;            // a login link is valid for 15 minutes
const SESSION_TTL = 7776000;      // stay logged in for 90 days
const BOT_CLOCK_SKEW = 300;       // bot requests older than 5 minutes are refused

function cfg(): array {
    static $c = null;
    if ($c === null) {
        $path = getenv('CG_CONFIG') ?: __DIR__ . '/config.php';
        $c = require $path;
    }
    return $c;
}

function db(): PDO {
    static $pdo = null;
    if ($pdo) return $pdo;
    $c = cfg();
    $pdo = new PDO($c['dsn'], $c['db_user'] ?? null, $c['db_pass'] ?? null, [
        PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
    ]);
    $pdo->exec("CREATE TABLE IF NOT EXISTS cg_users (tg_id BIGINT PRIMARY KEY, phone VARCHAR(20) NOT NULL, name VARCHAR(120) NOT NULL DEFAULT '', created INT NOT NULL, last_login INT NOT NULL)");
    $pdo->exec("CREATE TABLE IF NOT EXISTS cg_logins (nonce CHAR(32) PRIMARY KEY, browser CHAR(64) NOT NULL, status VARCHAR(10) NOT NULL, tg_id BIGINT NULL, created INT NOT NULL)");
    $pdo->exec("CREATE TABLE IF NOT EXISTS cg_sessions (token CHAR(64) PRIMARY KEY, tg_id BIGINT NOT NULL, created INT NOT NULL, expires INT NOT NULL)");
    $pdo->exec("CREATE TABLE IF NOT EXISTS cg_roles (tg_id BIGINT PRIMARY KEY, role VARCHAR(10) NOT NULL, updated INT NOT NULL)");
    $pdo->exec("CREATE TABLE IF NOT EXISTS cg_orders (order_id BIGINT PRIMARY KEY, tg_id BIGINT NOT NULL, status VARCHAR(20) NOT NULL, data TEXT NOT NULL, created INT NOT NULL, updated INT NOT NULL)");
    return $pdo;
}

function out(int $code, array $body): void {
    http_response_code($code);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    header('X-Content-Type-Options: nosniff');
    echo json_encode($body, JSON_UNESCAPED_UNICODE);
    exit;
}

function is_https(): bool {
    return (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off')
        || (($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '') === 'https');
}

function set_cookie(string $name, string $value, int $expires): void {
    setcookie($name, $value, [
        'expires' => $expires, 'path' => '/', 'secure' => is_https(),
        'httponly' => true, 'samesite' => 'Lax',
    ]);
}

// Requests from the website must carry this header; a form on another site cannot add it.
function require_site_request(string $method): void {
    if (($_SERVER['REQUEST_METHOD'] ?? '') !== $method) out(405, ['error' => 'method']);
    if (($_SERVER['HTTP_X_CG'] ?? '') !== '1') out(403, ['error' => 'forbidden']);
}

function current_user(): ?array {
    $tok = $_COOKIE['cg_s'] ?? '';
    if (!preg_match('/^[a-f0-9]{64}$/', $tok)) return null;
    $st = db()->prepare('SELECT s.tg_id, u.phone, u.name FROM cg_sessions s JOIN cg_users u ON u.tg_id = s.tg_id WHERE s.token = ? AND s.expires > ?');
    $st->execute([hash('sha256', $tok), time()]);
    $u = $st->fetch();
    return $u ?: null;
}

function is_admin(int $tg): bool {
    $st = db()->prepare('SELECT role FROM cg_roles WHERE tg_id = ?');
    $st->execute([$tg]);
    return ($st->fetchColumn() ?: '') === 'admin';
}

function public_user(array $u): array {
    $r = ['phone' => $u['phone'], 'name' => $u['name']];
    if (isset($u['tg_id']) && is_admin((int)$u['tg_id'])) $r['admin'] = true;
    return $r;
}

function clean_phone(string $p): ?string {
    $d = preg_replace('/\D+/', '', $p);
    if (strlen($d) < 9 || strlen($d) > 15) return null;
    return '+' . $d;
}

// Loyalty card: 1 stamp per completed order of at least min_order, at most 1 stamp per day,
// `stamps` stamps = `discount` off. The bot applies the discount; the site only shows the card.
// Keep these numbers the same as "loyalty" in the bot's restaurant.json (override in config.php).
function loyalty_cfg(): array {
    $d = ['min_order' => 50000, 'stamps' => 5, 'discount' => 30000, 'redeem_min' => 50000, 'timezone' => 'Asia/Tashkent'];
    $site = [];   // the numbers the owner set in the admin panel win
    try {
        if (is_file(__DIR__ . '/site/restaurant.json')) {
            require_once __DIR__ . '/_site.php';
            $site = (array)(site_current()['data']['restaurant']['loyalty'] ?? []);
        }
    } catch (Throwable $e) { error_log('cg loyalty: ' . $e->getMessage()); }
    return array_merge($d, (array)(cfg()['loyalty'] ?? []), $site);
}

// Same rule as Shop.loyalty_state() in the bot's logic.py. $rows: status, data (JSON), created.
function loyalty_state(array $rows): array {
    $c = loyalty_cfg();
    $tz = new DateTimeZone($c['timezone']);
    $days = [];
    $redeemed = 0;
    foreach ($rows as $r) {
        $d = json_decode((string)$r['data'], true) ?: [];
        $disc = (int)($d['discount'] ?? 0);
        if ($r['status'] === 'done' && (int)($d['total'] ?? 0) + $disc >= $c['min_order']) {
            $days[(new DateTime('@' . (int)$r['created']))->setTimezone($tz)->format('Y-m-d')] = 1;
        }
        if ($disc > 0 && !in_array($r['status'], ['rejected', 'failed'], true)) $redeemed++;
    }
    $need = max(1, (int)$c['stamps']);
    $avail = max(0, count($days) - $redeemed * $need);
    return ['stamps' => min($avail, $need), 'need' => $need, 'ready' => $avail >= $need,
            'discount' => (int)$c['discount'], 'min_order' => (int)$c['min_order'], 'redeem_min' => (int)$c['redeem_min']];
}

