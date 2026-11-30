<?php

declare(strict_types=1);

ini_set('display_errors', '0');

require_once dirname(__DIR__) . '/src/bootstrap.php';

try {
    $config = ical_load_config();
} catch (Throwable) {
    http_response_code(500);
    header('Content-Type: text/plain; charset=utf-8');
    header('Cache-Control: no-store');
    echo "Konfiguration fehlt\n";
    exit;
}

$given = isset($_GET['token']) && is_string($_GET['token']) ? $_GET['token'] : '';
if (!hash_equals($config['token'], $given)) {
    http_response_code(403);
    header('Content-Type: text/plain; charset=utf-8');
    header('Cache-Control: no-store');
    echo "verweigert\n";
    exit;
}

$unitRequest = ical_requested_unit($config, $_GET);
$cron = isset($_GET['cron']) && is_string($_GET['cron']) && $_GET['cron'] === '1';

if ($cron) {
    ignore_user_abort(true);
    set_time_limit(120);
    require_once dirname(__DIR__) . '/src/rewrite.php';
    require_once dirname(__DIR__) . '/src/fetch.php';
    header('Content-Type: text/plain; charset=utf-8');
    header('Cache-Control: no-store');

    if ($unitRequest['present']) {
        if ($unitRequest['id'] === null) {
            http_response_code(404);
            echo "unbekannt\n";
            exit;
        }
        $ids = [$unitRequest['id']];
    } else {
        $ids = array_keys($config['units']);
    }

    $lines = [];
    $failed = false;
    foreach ($ids as $id) {
        $result = ical_refresh_unit($config, $id);
        $lines[] = $result['line'];
        $failed = $failed || !$result['ok'];
    }
    if ($failed) {
        http_response_code(502);
    }
    echo implode("\n", $lines) . "\n";
    exit;
}

if ($unitRequest['id'] === null) {
    http_response_code(404);
    header('Content-Type: text/plain; charset=utf-8');
    header('Cache-Control: no-store');
    echo "unbekannt\n";
    exit;
}

$cache = ical_unit_cache_file($config, $unitRequest['id']);
if (!is_file($cache) || !is_readable($cache)) {
    http_response_code(503);
    header('Content-Type: text/plain; charset=utf-8');
    header('Cache-Control: no-store');
    header('Retry-After: 300');
    echo "Kalender noch nicht im Cache\n";
    exit;
}

header('Content-Type: text/calendar; charset=utf-8');
header('Cache-Control: private, max-age=300');
header('Content-Disposition: inline; filename="' . $unitRequest['id'] . '.ics"');
readfile($cache);
