<?php
// Admin panel: read and change the website's menu and settings (see _site.php). Admins only.
//   GET                      newest version, history and when the bot last fetched the menu
//   GET ?rev=N               an older version (to look at before restoring it)
//   POST {"action":"save","base":rev,"data":{restaurant,menu},"note":"..."}
//   POST {"action":"restore","rev":N}
//   POST {"action":"publish"}  rebuild index.html from the newest version (after a new template upload)
declare(strict_types=1);
require __DIR__ . '/_site.php';

$method = $_SERVER['REQUEST_METHOD'] ?? '';
require_site_request($method === 'POST' ? 'POST' : 'GET');
$u = current_user();
if (!$u) out(401, ['error' => 'login']);
if (!is_admin((int)$u['tg_id'])) out(403, ['error' => 'not_admin']);
$tg = (int)$u['tg_id'];

try {
    if ($method === 'GET') {
        if (isset($_GET['rev'])) {
            $d = site_version((int)$_GET['rev']);
            if (!$d) out(404, ['error' => 'rev']);
            out(200, ['rev' => (int)$_GET['rev'], 'data' => $d]);
        }
        $cur = site_current();
        out(200, ['rev' => $cur['rev'], 'data' => $cur['data'], 'created' => $cur['created'],
                  'history' => site_history(), 'bot' => kv_get('bot_sync')]);
    }
    $in = json_decode(file_get_contents('php://input') ?: '', true);
    if (!is_array($in)) out(400, ['error' => 'json']);
    $act = (string)($in['action'] ?? '');
    if ($act === 'save') {
        $rev = site_save((array)($in['data'] ?? []), $tg, (string)($in['note'] ?? ''), (int)($in['base'] ?? 0));
        out(200, ['ok' => true, 'rev' => $rev]);
    }
    if ($act === 'restore') {
        $d = site_version((int)($in['rev'] ?? 0));
        if (!$d) out(404, ['error' => 'rev']);
        $rev = site_save($d, $tg, 'restore ' . (int)$in['rev']);
        out(200, ['ok' => true, 'rev' => $rev]);
    }
    if ($act === 'publish') {
        site_publish(site_current()['data']);
        out(200, ['ok' => true]);
    }
    out(400, ['error' => 'action']);
} catch (RangeException $e) {
    out(409, ['error' => 'conflict']);
} catch (InvalidArgumentException $e) {
    out(422, ['error' => 'invalid', 'detail' => $e->getMessage()]);
} catch (Throwable $e) {
    error_log('cg content.php: ' . $e->getMessage());
    out(500, ['error' => 'server', 'detail' => $e->getMessage()]);
}
