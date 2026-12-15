<?php
declare(strict_types=1);
require __DIR__ . '/_lib.php';
require_site_request('POST');

$tok = $_COOKIE['cg_s'] ?? '';
if (preg_match('/^[a-f0-9]{64}$/', $tok)) {
    db()->prepare('DELETE FROM cg_sessions WHERE token = ?')->execute([hash('sha256', $tok)]);
}
set_cookie('cg_s', '', 1);
out(200, ['ok' => true]);
