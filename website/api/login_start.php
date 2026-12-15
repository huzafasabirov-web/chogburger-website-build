<?php
// Starts a phone login: the website opens the bot with this code, the bot confirms the phone.
declare(strict_types=1);
require __DIR__ . '/_lib.php';
require_site_request('POST');

$pdo = db();
$now = time();
$pdo->prepare('DELETE FROM cg_logins WHERE created < ?')->execute([$now - LOGIN_TTL]);

$nonce = bin2hex(random_bytes(16));
$browser = bin2hex(random_bytes(32));
$pdo->prepare('INSERT INTO cg_logins (nonce, browser, status, tg_id, created) VALUES (?, ?, ?, NULL, ?)')
    ->execute([$nonce, hash('sha256', $browser), 'pending', $now]);

set_cookie('cg_ln', $browser, $now + LOGIN_TTL);
out(200, ['nonce' => $nonce, 'bot_url' => 'https://t.me/' . cfg()['bot_username'] . '?start=L' . $nonce]);
