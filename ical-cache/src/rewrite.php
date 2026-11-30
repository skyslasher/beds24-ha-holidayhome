<?php

declare(strict_types=1);

/**
 * @return list<string>
 */
function ical_unfold_lines(string $raw): array
{
    if (str_starts_with($raw, "\xEF\xBB\xBF")) {
        $raw = substr($raw, 3);
    }
    $raw = str_replace(["\r\n", "\r"], "\n", $raw);
    $physical = explode("\n", $raw);
    $lines = [];
    foreach ($physical as $line) {
        if ($lines !== [] && $line !== '' && ($line[0] === ' ' || $line[0] === "\t")) {
            $lines[count($lines) - 1] .= substr($line, 1);
            continue;
        }
        $lines[] = $line;
    }
    while ($lines !== [] && end($lines) === '') {
        array_pop($lines);
    }

    return $lines;
}

function ical_fold_line(string $line): string
{
    if (strlen($line) <= 75) {
        return $line;
    }

    $chunks = [];
    $limit = 75;
    while (strlen($line) > $limit) {
        $take = $limit;
        while ($take > 1 && (ord($line[$take]) & 0xC0) === 0x80) {
            $take--;
        }
        $chunks[] = substr($line, 0, $take);
        $line = substr($line, $take);
        $limit = 74;
    }
    $chunks[] = $line;

    $folded = array_shift($chunks);
    foreach ($chunks as $chunk) {
        $folded .= "\r\n " . $chunk;
    }

    return $folded;
}

/**
 * @return array{0: string, 1: string}
 */
function ical_split_line(string $line): array
{
    $length = strlen($line);
    $quoted = false;
    for ($i = 0; $i < $length; $i++) {
        $char = $line[$i];
        if ($char === '"') {
            $quoted = !$quoted;
            continue;
        }
        if ($char === ':' && !$quoted) {
            return [substr($line, 0, $i), substr($line, $i + 1)];
        }
    }

    return [$line, ''];
}

/**
 * @return array{0: string, 1: string}
 */
function ical_name_value(string $line): array
{
    [$left, $value] = ical_split_line($line);
    $semi = strpos($left, ';');
    $name = strtoupper($semi === false ? $left : substr($left, 0, $semi));

    return [$name, $value];
}

function ical_unescape_text(string $value): string
{
    $out = '';
    $length = strlen($value);
    for ($i = 0; $i < $length; $i++) {
        if ($value[$i] !== '\\' || $i + 1 >= $length) {
            $out .= $value[$i];
            continue;
        }
        $next = $value[++$i];
        $out .= match ($next) {
            'n', 'N' => "\n",
            '\\' => '\\',
            ';' => ';',
            ',' => ',',
            default => $next,
        };
    }

    return $out;
}

function ical_clock_from_text(string $text, string $field): ?string
{
    if ($field === '') {
        return null;
    }
    $pattern = '/^' . preg_quote($field, '/') . '[ \t]*:[ \t]*([^\r\n]*)$/m';
    if (!preg_match($pattern, $text, $matches)) {
        return null;
    }

    return ical_valid_time($matches[1]);
}

function ical_event_day(string $value): ?string
{
    $value = trim($value);
    if (!preg_match('/^(\d{8})(?:T.*)?$/', $value, $matches)) {
        return null;
    }
    $ymd = $matches[1];
    $parsed = DateTimeImmutable::createFromFormat('!Ymd', $ymd);
    if ($parsed === false || $parsed->format('Ymd') !== $ymd) {
        return null;
    }

    return $ymd;
}

function ical_at_time(string $ymd, string $hhmm, DateTimeZone $zone): DateTimeImmutable
{
    $day = substr($ymd, 0, 4) . '-' . substr($ymd, 4, 2) . '-' . substr($ymd, 6, 2);

    return new DateTimeImmutable($day . ' ' . $hhmm . ':00', $zone);
}

function ical_format_stamp(string $property, DateTimeImmutable $moment, string $timezone): string
{
    return $property . ';TZID=' . $timezone . ':' . $moment->format('Ymd\THis');
}

/**
 * @param list<string> $lines
 * @param array{
 *   default_arrival: string,
 *   default_departure: string,
 *   arrival_field: string,
 *   departure_field: string,
 *   timezone: string
 * } $options
 * @return list<string>
 */
function ical_rewrite_event(array $lines, array $options): array
{
    $startDay = null;
    $endDay = null;
    $descriptions = [];

    foreach ($lines as $line) {
        [$name, $value] = ical_name_value($line);
        if ($name === 'DTSTART' && $startDay === null) {
            $startDay = ical_event_day($value);
        } elseif ($name === 'DTEND' && $endDay === null) {
            $endDay = ical_event_day($value);
        } elseif ($name === 'DESCRIPTION') {
            $descriptions[] = ical_unescape_text($value);
        }
    }

    if ($startDay === null || $endDay === null) {
        return $lines;
    }

    $zone = new DateTimeZone($options['timezone']);
    $text = implode("\n", $descriptions);
    $arrival = ical_clock_from_text($text, $options['arrival_field']) ?? $options['default_arrival'];
    $departure = ical_clock_from_text($text, $options['departure_field']) ?? $options['default_departure'];

    $start = ical_at_time($startDay, $arrival, $zone);
    $end = ical_at_time($endDay, $departure, $zone);
    if ($end <= $start) {
        $end = $end->modify('+1 day');
    }

    $timezone = $options['timezone'];
    $rewritten = [];
    foreach ($lines as $line) {
        [$name] = ical_name_value($line);
        if ($name === 'DTSTART') {
            $rewritten[] = ical_format_stamp('DTSTART', $start, $timezone);
        } elseif ($name === 'DTEND') {
            $rewritten[] = ical_format_stamp('DTEND', $end, $timezone);
        } else {
            $rewritten[] = $line;
        }
    }

    return $rewritten;
}

/**
 * @param array{
 *   color: string,
 *   default_arrival: string,
 *   default_departure: string,
 *   arrival_field: string,
 *   departure_field: string,
 *   timezone: string
 * } $options
 */
function ical_rewrite(string $ics, array $options): string
{
    $lines = ical_unfold_lines($ics);
    $output = [];
    $stack = [];
    $capturing = false;
    $eventDepth = 0;
    $eventLines = [];
    $sawCalendar = false;

    foreach ($lines as $line) {
        [$name, $value] = ical_name_value($line);
        $component = strtoupper(trim($value));

        if ($capturing) {
            $eventLines[] = $line;
            if ($name === 'BEGIN') {
                $eventDepth++;
            } elseif ($name === 'END') {
                $eventDepth--;
                if ($eventDepth === 0) {
                    foreach (ical_rewrite_event($eventLines, $options) as $eventLine) {
                        $output[] = $eventLine;
                    }
                    $capturing = false;
                    $eventLines = [];
                }
            }
            continue;
        }

        if ($name === 'BEGIN' && $component === 'VEVENT') {
            $capturing = true;
            $eventDepth = 1;
            $eventLines = [$line];
            continue;
        }

        if (($name === 'COLOR' || $name === 'X-APPLE-CALENDAR-COLOR')
            && $stack !== [] && end($stack) === 'VCALENDAR'
        ) {
            continue;
        }

        $output[] = $line;

        if ($name === 'BEGIN') {
            $stack[] = $component;
            if ($component === 'VCALENDAR') {
                $sawCalendar = true;
                $output[] = 'COLOR:' . $options['color'];
                $output[] = 'X-APPLE-CALENDAR-COLOR:' . $options['color'];
            }
        } elseif ($name === 'END' && $stack !== []) {
            array_pop($stack);
        }
    }

    if (!$sawCalendar) {
        throw new RuntimeException('Kein Kalender');
    }

    $folded = array_map('ical_fold_line', $output);

    return implode("\r\n", $folded) . "\r\n";
}

function ical_self_check(): int
{
    $options = [
        'color' => '#1A73E8',
        'default_arrival' => '15:00',
        'default_departure' => '10:00',
        'arrival_field' => 'ARRIVAL-TIME',
        'departure_field' => 'DEPARTURE-TIME',
        'timezone' => 'Europe/Berlin',
    ];

    $sample = <<<'ICS'
BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//ical-cache//self-check//DE
COLOR:#000000
X-APPLE-CALENDAR-COLOR:#000000
BEGIN:VEVENT
UID:mit-zeiten@example
DTSTART;VALUE=DATE:20260501
DTEND;VALUE=DATE:20260503
SUMMARY:Mit Zeiten
DESCRIPTION:Gast\nARRIVAL-TIME: 11:30\nDEPARTURE-TI
 ME: 09:15\nPIN: 4821
END:VEVENT
BEGIN:VEVENT
UID:ohne-zeiten@example
DTSTART;VALUE=DATE:20260610
DTEND;VALUE=DATE:20260611
SUMMARY:Ohne Zeiten
DESCRIPTION:Keine Uhrzeit in diesem Text
END:VEVENT
BEGIN:VEVENT
UID:tagesrand@example
DTSTART;VALUE=DATE:20260701
DTEND;VALUE=DATE:20260701
SUMMARY:Ende nicht nach Anfang
DESCRIPTION:ARRIVAL-TIME: 18:00\nDEPARTURE-TIME: 10:00
END:VEVENT
BEGIN:VEVENT
UID:ungueltig@example
DTSTART;VALUE=DATE:20260801
DTEND;VALUE=DATE:20260804
SUMMARY:Ungueltige Zeiten
DESCRIPTION:ARRIVAL-TIME: 25:99\nDEPARTURE-TIME: abend
END:VEVENT
END:VCALENDAR
ICS;

    $customOptions = $options;
    $customOptions['arrival_field'] = 'ANKUNFT';
    $customOptions['departure_field'] = 'ABREISE';
    $custom = <<<'ICS'
BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:eigene-felder@example
DTSTART;VALUE=DATE:20260901
DTEND;VALUE=DATE:20260902
DESCRIPTION:ANKUNFT: 12:00\nABREISE: 09:00
END:VEVENT
END:VCALENDAR
ICS;

    $expected = [
        'mit-zeiten@example' => ['20260501T113000', '20260503T091500'],
        'ohne-zeiten@example' => ['20260610T150000', '20260611T100000'],
        'tagesrand@example' => ['20260701T180000', '20260702T100000'],
        'ungueltig@example' => ['20260801T150000', '20260804T100000'],
        'eigene-felder@example' => ['20260901T120000', '20260902T090000'],
    ];

    try {
        $main = ical_rewrite($sample, $options);
        $extra = ical_rewrite($custom, $customOptions);
    } catch (Throwable $error) {
        fwrite(STDERR, "Selbsttest fehlgeschlagen\n");
        return 1;
    }

    $combined = $main . $extra;
    if (!str_contains($main, 'PIN: 4821')) {
        fwrite(STDERR, "Selbsttest fehlgeschlagen\n");
        return 1;
    }

    $colors = 0;
    $apple = 0;
    $found = [];
    $currentUid = null;
    foreach (ical_unfold_lines($combined) as $line) {
        if ($line === 'COLOR:' . $options['color']) {
            $colors++;
        } elseif ($line === 'X-APPLE-CALENDAR-COLOR:' . $options['color']) {
            $apple++;
        } elseif (str_starts_with($line, 'COLOR:') || str_starts_with($line, 'X-APPLE-CALENDAR-COLOR:')) {
            fwrite(STDERR, "Selbsttest fehlgeschlagen\n");
            return 1;
        }
        [$name, $value] = ical_name_value($line);
        if ($name === 'UID') {
            $currentUid = $value;
            $found[$currentUid] = ['', ''];
        } elseif ($name === 'DTSTART' && $currentUid !== null) {
            $found[$currentUid][0] = $line;
        } elseif ($name === 'DTEND' && $currentUid !== null) {
            $found[$currentUid][1] = $line;
        }
    }

    if ($colors !== 2 || $apple !== 2) {
        fwrite(STDERR, "Selbsttest fehlgeschlagen\n");
        return 1;
    }

    foreach ($expected as $uid => [$start, $end]) {
        $stampStart = 'DTSTART;TZID=Europe/Berlin:' . $start;
        $stampEnd = 'DTEND;TZID=Europe/Berlin:' . $end;
        if (($found[$uid][0] ?? '') !== $stampStart || ($found[$uid][1] ?? '') !== $stampEnd) {
            fwrite(STDERR, "Selbsttest fehlgeschlagen\n");
            return 1;
        }
        if (str_contains($found[$uid][0], 'VALUE=DATE') || str_contains($found[$uid][1], 'VALUE=DATE')) {
            fwrite(STDERR, "Selbsttest fehlgeschlagen\n");
            return 1;
        }
        echo $uid . ' ' . $start . ' ' . $end . "\n";
    }

    echo "Selbsttest ok\n";

    return 0;
}

if (PHP_SAPI === 'cli' && realpath((string) ($_SERVER['SCRIPT_FILENAME'] ?? '')) === realpath(__FILE__)) {
    require_once __DIR__ . '/bootstrap.php';
    exit(ical_self_check());
}
