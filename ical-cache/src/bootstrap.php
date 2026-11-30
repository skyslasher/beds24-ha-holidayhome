<?php

declare(strict_types=1);

function ical_cache_root(): string
{
    return dirname(__DIR__);
}

function ical_normalize_path(string $path): string
{
    $parts = [];
    foreach (explode('/', str_replace('\\', '/', $path)) as $part) {
        if ($part === '' || $part === '.') {
            continue;
        }
        if ($part === '..') {
            array_pop($parts);
            continue;
        }
        $parts[] = $part;
    }

    return '/' . implode('/', $parts);
}

function ical_valid_time(string $time): ?string
{
    $time = trim($time);
    if (!preg_match('/^([01]\d|2[0-3]):([0-5]\d)$/', $time, $matches)) {
        return null;
    }

    return $matches[1] . ':' . $matches[2];
}

function ical_valid_unit_id(string $id): bool
{
    return (bool) preg_match('/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/', $id);
}

function ical_config_fail(): never
{
    throw new RuntimeException('Konfiguration unvollstaendig');
}

function ical_field_name(mixed $value): string
{
    if (!is_string($value)) {
        ical_config_fail();
    }
    $name = trim($value);
    if ($name === '' || preg_match('/[\r\n:]/', $name)) {
        ical_config_fail();
    }

    return $name;
}

/**
 * @param array<string, mixed> $section
 * @return array{
 *   color: string,
 *   default_arrival: string,
 *   default_departure: string,
 *   arrival_field: string,
 *   departure_field: string,
 *   source_url: string,
 *   timezone: string
 * }
 */
function ical_compile_unit(array $section, string $timezone): array
{
    foreach (['color', 'default_arrival', 'default_departure', 'arrival_field', 'departure_field', 'source_url'] as $key) {
        if (!isset($section[$key]) || !is_string($section[$key]) || trim($section[$key]) === '') {
            ical_config_fail();
        }
    }

    $color = trim($section['color']);
    if (!preg_match('/^#[0-9A-Fa-f]{6}$/', $color)) {
        ical_config_fail();
    }

    $arrival = ical_valid_time($section['default_arrival']);
    $departure = ical_valid_time($section['default_departure']);
    if ($arrival === null || $departure === null) {
        ical_config_fail();
    }

    $source = trim($section['source_url']);
    $scheme = strtolower((string) parse_url($source, PHP_URL_SCHEME));
    if (!in_array($scheme, ['http', 'https'], true)) {
        ical_config_fail();
    }

    return [
        'color' => $color,
        'default_arrival' => $arrival,
        'default_departure' => $departure,
        'arrival_field' => ical_field_name($section['arrival_field']),
        'departure_field' => ical_field_name($section['departure_field']),
        'source_url' => $source,
        'timezone' => $timezone,
    ];
}

/**
 * @return array{
 *   token: string,
 *   unit_parameter: string,
 *   timezone: string,
 *   cache_dir: string,
 *   units: array<string, array{
 *     color: string,
 *     default_arrival: string,
 *     default_departure: string,
 *     arrival_field: string,
 *     departure_field: string,
 *     source_url: string,
 *     timezone: string
 *   }>
 * }
 */
function ical_load_config(?string $path = null): array
{
    $path ??= ical_cache_root() . '/config.ini';
    if (!is_file($path)) {
        throw new RuntimeException('Konfiguration fehlt');
    }

    $ini = parse_ini_file($path, true, INI_SCANNER_RAW);
    if (!is_array($ini) || !isset($ini['global']) || !is_array($ini['global'])) {
        ical_config_fail();
    }

    $global = $ini['global'];
    unset($ini['global']);

    if (!isset($global['token']) || !is_string($global['token']) || $global['token'] === '') {
        ical_config_fail();
    }

    $parameter = 'room';
    if (isset($global['unit_parameter']) && is_string($global['unit_parameter']) && trim($global['unit_parameter']) !== '') {
        $parameter = trim($global['unit_parameter']);
    }
    if (!preg_match('/^[A-Za-z][A-Za-z0-9_]{0,31}$/', $parameter)
        || in_array(strtolower($parameter), ['token', 'cron'], true)
    ) {
        ical_config_fail();
    }

    if (!isset($global['timezone']) || !is_string($global['timezone'])) {
        ical_config_fail();
    }
    $timezone = trim($global['timezone']);
    try {
        new DateTimeZone($timezone);
    } catch (Exception) {
        ical_config_fail();
    }

    if (!isset($global['cache_dir']) || !is_string($global['cache_dir']) || trim($global['cache_dir']) === '') {
        ical_config_fail();
    }
    $configuredDir = trim($global['cache_dir']);
    $root = ical_cache_root();
    $cacheDir = str_starts_with($configuredDir, '/')
        ? $configuredDir
        : $root . '/' . $configuredDir;
    $cacheDir = ical_normalize_path($cacheDir);
    $public = ical_normalize_path($root . '/public');
    if ($cacheDir === $public || str_starts_with($cacheDir, $public . '/')) {
        ical_config_fail();
    }

    $units = [];
    foreach ($ini as $id => $section) {
        if (!is_string($id) || !is_array($section) || !ical_valid_unit_id($id)) {
            ical_config_fail();
        }
        $units[$id] = ical_compile_unit($section, $timezone);
    }
    if ($units === []) {
        ical_config_fail();
    }

    return [
        'token' => $global['token'],
        'unit_parameter' => $parameter,
        'timezone' => $timezone,
        'cache_dir' => $cacheDir,
        'units' => $units,
    ];
}

function ical_unit_cache_file(array $config, string $unitId): string
{
    return $config['cache_dir'] . '/' . $unitId . '.ics';
}

/**
 * @param array<string, mixed> $query
 * @return array{present: bool, id: ?string}
 */
function ical_requested_unit(array $config, array $query): array
{
    $name = $config['unit_parameter'];
    if (!array_key_exists($name, $query)) {
        return ['present' => false, 'id' => null];
    }
    $value = $query[$name];
    if (!is_string($value) || !ical_valid_unit_id($value) || !isset($config['units'][$value])) {
        return ['present' => true, 'id' => null];
    }

    return ['present' => true, 'id' => $value];
}

function ical_write_cache(string $path, string $body): void
{
    $dir = dirname($path);
    if (!is_dir($dir) && !mkdir($dir, 0750, true) && !is_dir($dir)) {
        throw new RuntimeException('Cache nicht schreibbar');
    }

    $tmp = $dir . '/.' . bin2hex(random_bytes(8)) . '.ics.tmp';
    $handle = fopen($tmp, 'wb');
    if ($handle === false) {
        throw new RuntimeException('Cache nicht schreibbar');
    }

    try {
        if (fwrite($handle, $body) !== strlen($body) || !fflush($handle)) {
            throw new RuntimeException('Cache nicht schreibbar');
        }
    } catch (Throwable $error) {
        fclose($handle);
        @unlink($tmp);
        throw $error;
    }
    fclose($handle);

    if (!rename($tmp, $path)) {
        @unlink($tmp);
        throw new RuntimeException('Cache nicht schreibbar');
    }
}
