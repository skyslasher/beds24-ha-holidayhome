<?php

declare(strict_types=1);

function ical_fetch_source(string $url): string
{
    if (function_exists('curl_init')) {
        return ical_fetch_curl($url);
    }

    return ical_fetch_stream($url);
}

function ical_fetch_curl(string $url): string
{
    $handle = curl_init($url);
    if ($handle === false) {
        throw new RuntimeException('Quelle nicht erreichbar');
    }

    $options = [
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_FOLLOWLOCATION => true,
        CURLOPT_MAXREDIRS => 3,
        CURLOPT_CONNECTTIMEOUT => 10,
        CURLOPT_TIMEOUT => 30,
        CURLOPT_USERAGENT => 'ical-cache/1.0',
    ];
    if (defined('CURLOPT_PROTOCOLS_STR')) {
        $options[CURLOPT_PROTOCOLS_STR] = 'http,https';
    } elseif (defined('CURLOPT_PROTOCOLS') && defined('CURLPROTO_HTTP') && defined('CURLPROTO_HTTPS')) {
        $options[CURLOPT_PROTOCOLS] = CURLPROTO_HTTP | CURLPROTO_HTTPS;
    }
    curl_setopt_array($handle, $options);

    $body = curl_exec($handle);
    $code = (int) curl_getinfo($handle, CURLINFO_RESPONSE_CODE);
    curl_close($handle);

    return ical_accept_feed(is_string($body) ? $body : '', $code);
}

function ical_fetch_stream(string $url): string
{
    $context = stream_context_create([
        'http' => [
            'timeout' => 30,
            'ignore_errors' => true,
            'follow_location' => 1,
            'max_redirects' => 3,
            'header' => "User-Agent: ical-cache/1.0\r\n",
        ],
    ]);

    $handler = static function (): bool {
        return true;
    };
    set_error_handler($handler);
    try {
        $body = file_get_contents($url, false, $context);
    } finally {
        restore_error_handler();
    }

    $code = 0;
    if (isset($http_response_header) && is_array($http_response_header)) {
        foreach ($http_response_header as $header) {
            if (preg_match('/^HTTP\/\S+\s+(\d{3})\b/', $header, $matches)) {
                $code = (int) $matches[1];
            }
        }
    }

    return ical_accept_feed(is_string($body) ? $body : '', $code);
}

function ical_accept_feed(string $body, int $code): string
{
    if ($code !== 0 && ($code < 200 || $code >= 300)) {
        throw new RuntimeException('HTTP ' . $code);
    }
    if ($body === '' || $code === 0) {
        throw new RuntimeException('Quelle nicht erreichbar');
    }
    if (!str_contains($body, 'BEGIN:VCALENDAR')) {
        throw new RuntimeException('Antwort ohne Kalender');
    }

    return $body;
}

function ical_safe_error(Throwable $error): string
{
    $message = $error->getMessage();
    if (!preg_match('/^(HTTP \d{3}|Quelle nicht erreichbar|Antwort ohne Kalender|Kein Kalender|Cache nicht schreibbar)$/', $message)) {
        return 'Abruf fehlgeschlagen';
    }

    return $message;
}

/**
 * @return array{ok: bool, line: string}
 */
function ical_refresh_unit(array $config, string $id): array
{
    $unit = $config['units'][$id];
    try {
        $source = ical_fetch_source($unit['source_url']);
        $rewritten = ical_rewrite($source, $unit);
        ical_write_cache(ical_unit_cache_file($config, $id), $rewritten);
        $events = substr_count($rewritten, 'BEGIN:VEVENT');

        return ['ok' => true, 'line' => $id . ' ok ' . $events];
    } catch (Throwable $error) {
        return ['ok' => false, 'line' => $id . ' ' . ical_safe_error($error)];
    }
}
