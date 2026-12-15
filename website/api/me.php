<?php
// The logged-in customer's account: phone, name, loyalty stamps and recent orders.
declare(strict_types=1);
require __DIR__ . '/_lib.php';
require_site_request('GET');

$u = current_user();
if (!$u) out(200, ['user' => null]);

$st = db()->prepare('SELECT order_id, status, data, created FROM cg_orders WHERE tg_id = ? ORDER BY created DESC');
$st->execute([$u['tg_id']]);
$rows = $st->fetchAll();
$orders = [];
foreach (array_slice($rows, 0, 20) as $r) {
    $d = json_decode($r['data'], true) ?: [];
    $orders[] = [
        'id' => (int)$r['order_id'], 'status' => $r['status'], 'created' => (int)$r['created'],
        'total' => (int)($d['total'] ?? 0), 'discount' => (int)($d['discount'] ?? 0),
        'branch' => (string)($d['branch'] ?? ''), 'type' => (string)($d['type'] ?? ''), 'lines' => $d['lines'] ?? [],
    ];
}
out(200, ['user' => public_user($u), 'orders' => $orders, 'loyalty' => loyalty_state($rows)]);
