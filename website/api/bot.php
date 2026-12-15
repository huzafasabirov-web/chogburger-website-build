<?php
// Called only by the Telegram bot, signed with the shared secret from config.php.
//   login: the customer shared their own phone in the bot for a login code
//   order: an order was placed or its status changed
declare(strict_types=1);
require __DIR__ . '/_lib.php';

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') out(405, ['error' => 'method']);
$raw = file_get_contents('php://input') ?: '';
$sig = $_SERVER['HTTP_X_SIGNATURE'] ?? '';
$secret = cfg()['bot_secret'] ?? '';
// Refusals go to the website's error log (no personal data), so a failing bot link can be diagnosed.
if (strlen($secret) < 32) { error_log('cg bot.php: bot_secret in config.php is missing or shorter than 32 characters'); out(403, ['error' => 'signature']); }
if (!hash_equals(hash_hmac('sha256', $raw, $secret), $sig)) { error_log('cg bot.php: bad signature: SITE_SECRET in the bot config.env differs from bot_secret in config.php'); out(403, ['error' => 'signature']); }

$m = json_decode($raw, true);
if (!is_array($m)) { error_log('cg bot.php: body is not JSON'); out(400, ['error' => 'stale']); }
if (abs(time() - (int)($m['ts'] ?? 0)) > BOT_CLOCK_SKEW) { error_log('cg bot.php: request time is ' . (time() - (int)($m['ts'] ?? 0)) . ' s off: fix the bot server clock'); out(400, ['error' => 'stale']); }
error_log('cg bot.php: accepted ' . preg_replace('/[^a-z]/', '', (string)($m['kind'] ?? '')) . ' request');

$pdo = db();
$now = time();
$tg = (int)($m['tg_id'] ?? 0);
if ($tg <= 0) out(400, ['error' => 'tg_id']);

if (($m['kind'] ?? '') === 'login') {
    $nonce = (string)($m['nonce'] ?? '');
    $phone = clean_phone((string)($m['phone'] ?? ''));
    $name = mb_substr(trim((string)($m['name'] ?? '')), 0, 120);
    if (!preg_match('/^[a-f0-9]{32}$/', $nonce) || !$phone) out(400, ['error' => 'bad_request']);

    $st = $pdo->prepare('SELECT status, created FROM cg_logins WHERE nonce = ?');
    $st->execute([$nonce]);
    $row = $st->fetch();
    if (!$row || $row['created'] < $now - LOGIN_TTL) { error_log('cg bot.php: login code unknown or older than 15 minutes'); out(200, ['ok' => false, 'reason' => 'expired']); }

    // MySQL reports 0 changed rows when nothing changed, so check for the user separately.
    $ex = $pdo->prepare('SELECT 1 FROM cg_users WHERE tg_id = ?');
    $ex->execute([$tg]);
    if ($ex->fetch()) {
        $pdo->prepare('UPDATE cg_users SET phone = ?, name = ?, last_login = ? WHERE tg_id = ?')->execute([$phone, $name, $now, $tg]);
    } else {
        $pdo->prepare('INSERT INTO cg_users (tg_id, phone, name, created, last_login) VALUES (?, ?, ?, ?, ?)')
            ->execute([$tg, $phone, $name, $now, $now]);
    }
    // The bot decides who is an admin (an admin of a branch staff group, or the owner's ADMIN_CHAT_ID).
    $role = ($m['role'] ?? '') === 'admin' ? 'admin' : 'customer';
    $ex = $pdo->prepare('SELECT 1 FROM cg_roles WHERE tg_id = ?');
    $ex->execute([$tg]);
    if ($ex->fetch()) {
        $pdo->prepare('UPDATE cg_roles SET role = ?, updated = ? WHERE tg_id = ?')->execute([$role, $now, $tg]);
    } else {
        $pdo->prepare('INSERT INTO cg_roles (tg_id, role, updated) VALUES (?, ?, ?)')->execute([$tg, $role, $now]);
    }
    $pdo->prepare("UPDATE cg_logins SET status = 'ok', tg_id = ? WHERE nonce = ?")->execute([$tg, $nonce]);
    out(200, ['ok' => true]);
}

if (($m['kind'] ?? '') === 'order') {
    $o = $m['order'] ?? null;
    $id = (int)($o['id'] ?? 0);
    $status = (string)($o['status'] ?? '');
    if (!is_array($o) || $id <= 0 || !preg_match('/^[a-z]{2,20}$/', $status)) out(400, ['error' => 'bad_request']);
    $data = json_encode([
        'total' => (int)($o['total'] ?? 0), 'branch' => mb_substr((string)($o['branch'] ?? ''), 0, 60),
        'type' => ($o['type'] ?? '') === 'd' ? 'd' : 'p',
        'phone' => mb_substr((string)($o['phone'] ?? ''), 0, 20), 'name' => mb_substr((string)($o['name'] ?? ''), 0, 120),
        'address' => mb_substr((string)($o['address'] ?? ''), 0, 300), 'loc' => mb_substr((string)($o['loc'] ?? ''), 0, 200),
        'note' => mb_substr((string)($o['note'] ?? ''), 0, 300),
        'discount' => max(0, (int)($o['discount'] ?? 0)),
        'lines' => array_slice(array_map(fn($l) => [mb_substr((string)($l[0] ?? ''), 0, 80), (int)($l[1] ?? 0), (int)($l[2] ?? 0)], (array)($o['lines'] ?? [])), 0, 50),
    ], JSON_UNESCAPED_UNICODE);
    $created = (int)($o['created'] ?? $now);
    $up = $pdo->prepare('UPDATE cg_orders SET status = ?, data = ?, updated = ? WHERE order_id = ? AND tg_id = ?');
    $up->execute([$status, $data, $now, $id, $tg]);
    if ($up->rowCount() === 0) {
        $ex = $pdo->prepare('SELECT 1 FROM cg_orders WHERE order_id = ?');
        $ex->execute([$id]);
        if (!$ex->fetch()) {
            $pdo->prepare('INSERT INTO cg_orders (order_id, tg_id, status, data, created, updated) VALUES (?, ?, ?, ?, ?, ?)')
                ->execute([$id, $tg, $status, $data, $created, $now]);
        }
    }
    out(200, ['ok' => true]);
}

out(400, ['error' => 'kind']);
