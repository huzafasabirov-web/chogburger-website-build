<?php
// The website asks every few seconds whether the bot has confirmed the phone yet.
declare(strict_types=1);
require __DIR__ . '/_lib.php';
require_site_request('GET');

$nonce = $_GET['n'] ?? '';
$browser = $_COOKIE['cg_ln'] ?? '';
if (!preg_match('/^[a-f0-9]{32}$/', $nonce) || !preg_match('/^[a-f0-9]{64}$/', $browser)) out(400, ['error' => 'bad_request']);

$pdo = db();
$st = $pdo->prepare('SELECT status, tg_id, created FROM cg_logins WHERE nonce = ? AND browser = ?');
$st->execute([$nonce, hash('sha256', $browser)]);
$row = $st->fetch();
if (!$row || $row['created'] < time() - LOGIN_TTL) out(200, ['state' => 'expired']);
if ($row['status'] !== 'ok') out(200, ['state' => 'pending']);

// Confirmed: open a session for this browser and use up the login code.
$token = bin2hex(random_bytes(32));
$now = time();
$pdo->prepare('INSERT INTO cg_sessions (token, tg_id, created, expires) VALUES (?, ?, ?, ?)')
    ->execute([hash('sha256', $token), $row['tg_id'], $now, $now + SESSION_TTL]);
$pdo->prepare('DELETE FROM cg_logins WHERE nonce = ?')->execute([$nonce]);
$pdo->prepare('DELETE FROM cg_sessions WHERE expires < ?')->execute([$now]);
set_cookie('cg_s', $token, $now + SESSION_TTL);
set_cookie('cg_ln', '', 1);

$u = $pdo->prepare('SELECT tg_id, phone, name FROM cg_users WHERE tg_id = ?');
$u->execute([$row['tg_id']]);
out(200, ['state' => 'ok', 'user' => public_user($u->fetch())]);
