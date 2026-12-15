<?php
// Admin panel data. Only for people the bot marked as admins (staff-group admins or the owner).
declare(strict_types=1);
require __DIR__ . '/_lib.php';
require_site_request('GET');

$u = current_user();
if (!$u) out(401, ['error' => 'login']);
if (!is_admin((int)$u['tg_id'])) out(403, ['error' => 'not_admin']);

$tz = new DateTimeZone('Asia/Tashkent');
$today = (new DateTime('today', $tz))->getTimestamp();
$view = $_GET['view'] ?? 'summary';
$counted = fn(string $st) => !in_array($st, ['rejected', 'failed'], true);

function rows_since(int $since): array {
    $st = db()->prepare('SELECT order_id, tg_id, status, data, created FROM cg_orders WHERE created >= ? ORDER BY created DESC');
    $st->execute([$since]);
    $out = [];
    foreach ($st->fetchAll() as $r) {
        $d = json_decode($r['data'], true) ?: [];
        $out[] = ['id' => (int)$r['order_id'], 'tg' => (int)$r['tg_id'], 'status' => $r['status'], 'created' => (int)$r['created'],
            'total' => (int)($d['total'] ?? 0), 'branch' => (string)($d['branch'] ?? ''), 'type' => (string)($d['type'] ?? 'p'),
            'phone' => (string)($d['phone'] ?? ''), 'name' => (string)($d['name'] ?? ''), 'address' => (string)($d['address'] ?? ''),
            'loc' => (string)($d['loc'] ?? ''), 'note' => (string)($d['note'] ?? ''), 'lines' => $d['lines'] ?? []];
    }
    return $out;
}

if ($view === 'summary') {
    $orders = rows_since($today - 6 * 86400);
    $days = [];
    for ($i = 6; $i >= 0; $i--) {
        $d = (new DateTime('@' . ($today - $i * 86400)))->setTimezone($tz)->format('Y-m-d');
        $days[$d] = ['date' => $d, 'orders' => 0, 'revenue' => 0];
    }
    $t = ['orders' => 0, 'revenue' => 0, 'branches' => [], 'open' => 0, 'rejected' => 0];
    foreach ($orders as $o) {
        $d = (new DateTime('@' . $o['created']))->setTimezone($tz)->format('Y-m-d');
        if ($counted($o['status']) && isset($days[$d])) { $days[$d]['orders']++; $days[$d]['revenue'] += $o['total']; }
        if ($o['created'] < $today) continue;
        if (in_array($o['status'], ['new', 'accepted', 'delivering', 'ready'], true)) $t['open']++;
        if (!$counted($o['status'])) { $t['rejected']++; continue; }
        $t['orders']++; $t['revenue'] += $o['total'];
        $b = $o['branch'] ?: '?';
        $t['branches'][$b] = $t['branches'][$b] ?? ['orders' => 0, 'revenue' => 0];
        $t['branches'][$b]['orders']++; $t['branches'][$b]['revenue'] += $o['total'];
    }
    $cust = (int)db()->query('SELECT COUNT(*) FROM cg_users')->fetchColumn();
    out(200, ['today' => $t, 'days' => array_values($days), 'accounts' => $cust]);
}

if ($view === 'orders') {
    $range = ['today' => $today, '7d' => $today - 6 * 86400, '30d' => $today - 29 * 86400, 'all' => 0][$_GET['range'] ?? 'today'] ?? $today;
    $branch = (string)($_GET['branch'] ?? '');
    $status = (string)($_GET['status'] ?? '');
    $list = array_values(array_filter(rows_since($range), function ($o) use ($branch, $status) {
        if ($branch !== '' && $o['branch'] !== $branch) return false;
        if ($status === 'open') return in_array($o['status'], ['new', 'accepted', 'delivering', 'ready'], true);
        return $status === '' || $o['status'] === $status;
    }));
    $branches = array_values(array_unique(array_filter(array_map(fn($o) => $o['branch'], rows_since(0)))));
    out(200, ['orders' => array_slice($list, 0, 500), 'count' => count($list), 'branches' => $branches]);
}

if ($view === 'customers') {
    $by = [];
    foreach (array_reverse(rows_since(0)) as $o) {          // oldest first, so the newest details win
        $c = $by[$o['tg']] ?? ['orders' => 0, 'spent' => 0, 'first' => $o['created'], 'last' => 0, 'phone' => '', 'name' => ''];
        if ($counted($o['status'])) { $c['orders']++; $c['spent'] += $o['total']; }
        $c['last'] = $o['created'];
        if ($o['phone']) $c['phone'] = $o['phone'];
        if ($o['name']) $c['name'] = $o['name'];
        $by[$o['tg']] = $c;
    }
    foreach (db()->query('SELECT tg_id, phone, name FROM cg_users')->fetchAll() as $a) {
        $c = $by[(int)$a['tg_id']] ?? ['orders' => 0, 'spent' => 0, 'first' => 0, 'last' => 0, 'phone' => '', 'name' => ''];
        $c['phone'] = $a['phone']; if ($a['name']) $c['name'] = $a['name'];
        $c['account'] = true;
        $by[(int)$a['tg_id']] = $c;
    }
    $list = array_values($by);
    usort($list, fn($a, $b) => [$b['orders'], $b['last']] <=> [$a['orders'], $a['last']]);
    out(200, ['customers' => array_slice($list, 0, 1000), 'count' => count($list)]);
}

if ($view === 'sales') {
    // Gross sales = totals of every order except rejected and failed ones, grouped by month and year (Tashkent time).
    $blank = fn() => ['orders' => 0, 'revenue' => 0, 'branches' => []];
    $add = function (array &$b, array $o) {
        $b['orders']++; $b['revenue'] += $o['total'];
        $k = $o['branch'] ?: '?';
        $b['branches'][$k] = ($b['branches'][$k] ?? 0) + $o['total'];
    };
    $all = $blank(); $years = []; $months = []; $names = []; $first = 0;
    foreach (rows_since(0) as $o) {
        if (!$counted($o['status'])) continue;
        $dt = (new DateTime('@' . $o['created']))->setTimezone($tz);
        $y = $dt->format('Y'); $m = $dt->format('Y-m');
        $years[$y] = $years[$y] ?? $blank() + ['key' => $y];
        $months[$m] = $months[$m] ?? $blank() + ['key' => $m];
        $add($all, $o); $add($years[$y], $o); $add($months[$m], $o);
        $names[$o['branch'] ?: '?'] = true;
        $first = $first ? min($first, $o['created']) : $o['created'];
    }
    krsort($years); krsort($months);
    out(200, ['all' => $all, 'years' => array_values($years), 'months' => array_values($months),
              'branches' => array_keys($names), 'since' => $first]);
}

out(400, ['error' => 'view']);
