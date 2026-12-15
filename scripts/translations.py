"""Read the complete ParaTranz PO and render game-format text templates."""
from collections import defaultdict
import hashlib
import json
import re
import struct

SLOT = re.compile(rb'\{\{@([^{}]+?)@\}\}')
FORMAT = re.compile(r'%%|%[-+ #0]*(?:\d+|\*)?(?:\.(?:\d*|\*))?(?:hh|ll|l|h|I32|I64|z|j|t|L)?[diuoxXfFeEgGaAcspn]')
PACKETS = ('.pak', '.pkk', '.sol', '.mpk')


def read_po(path):
    """The singular PO subset used by this game, including escaped and continued lines."""
    result = {}
    entry = {}
    fuzzy = False
    field = None

    def flush():
        nonlocal field, fuzzy
        if entry:
            if 'msgid' not in entry or 'msgstr' not in entry:
                raise ValueError(f'Incomplete PO entry near line {line_no}')
            key = entry.get('msgctxt')
            if key:
                if key in result:
                    raise ValueError(f'Duplicate PO ID: {key}')
                result[key] = (entry['msgid'], '' if fuzzy else entry['msgstr'])
            elif entry['msgid']:
                raise ValueError(f'Missing msgctxt near line {line_no}')
        entry.clear()
        field, fuzzy = None, False

    with path.open(encoding='utf-8-sig') as stream:
        for line_no, raw in enumerate(stream, 1):
            line = raw.strip()
            if not line or ('msgstr' in entry and not line.startswith('"')):
                flush()
            if not line or line.startswith('#'):
                if line.startswith('#,'):
                    fuzzy |= 'fuzzy' in map(str.strip, line[2:].split(','))
                continue
            if not line.startswith('"'):
                match = re.fullmatch(r'(msgctxt|msgid|msgstr)\s+(".*")', line)
                if not match or match[1] in entry:
                    raise ValueError(f'Invalid PO field on line {line_no}')
                field, line = match.groups()
                entry[field] = ''
            if not field:
                raise ValueError(f'Orphan PO continuation on line {line_no}')
            try:
                entry[field] += json.loads(line)
            except ValueError as exc:
                raise ValueError(f'PO line {line_no}: {exc}') from exc
    flush()
    return result


def validate(key, original, value):
    if '\0' in value:
        raise ValueError(f'NUL in {key}')
    if key.startswith('redux:'):
        raise ValueError(f'{key} is compiled into the game and cannot be translated by ZIP')
    if key.startswith('mcx:'):
        def tokens(s):
            return [x for x in FORMAT.findall(s) if x != '%%']
        expected = tokens(original)
        if tokens(value) != expected or (expected and '%' in FORMAT.sub('', value)):
            raise ValueError(f'Preserve format parameters in {key}')
    if key.startswith(('fit:', 'component:')) and any(c in value for c in '"\r\n'):
        raise ValueError(f'Use single-line text without ASCII quotes in {key}')
    if key.startswith('component:') and not key.endswith(':description'):
        name = key.endswith(':name')
        if (',' in value or len(value) > (30 if name else 15)
                or name and 'undefined' in (original, value)):
            raise ValueError(f'Invalid component name/abbreviation: {key}')


def translations(po, catalog):
    rows = read_po(po)
    if rows.keys() != catalog.keys():
        raise ValueError(f'Wrong PO catalog, missing or unknown IDs: {sorted(rows.keys() ^ catalog.keys())[:5]}')
    edits = {}
    targets = defaultdict(list)
    for key in sorted(rows):
        original, value = rows[key]
        def matches(text):
            return hashlib.sha256(text.encode()).hexdigest() == catalog[key]
        if not matches(original):
            # Some ParaTranz exports quote physical line breaks twice.
            original = original.replace(r'\r', '\r').replace(r'\n', '\n')
            if not matches(original):
                raise ValueError(f'Original text changed: {key}')
            value = value.replace(r'\r', '\r').replace(r'\n', '\n')
        if value and value != original:
            validate(key, original, value)
            edits[key] = (original, value)
            if key.startswith('component:'):
                target = 'data/objects/' + ('desc.fit' if key.endswith(':description') else 'compbas.csv')
            elif key.startswith('mcx:'):
                continue
            else:
                target = key.split(':')[1].split('#')[0]
            targets[target].append(key)
        rows[key] = (original, value)
    return rows, edits, targets


def render(templates, target, rows, expected):
    seen = set()

    def replace(match):
        key = match[1].decode()
        if key in seen:
            raise ValueError(f'Duplicate template field: {key}')
        seen.add(key)
        original, value = rows[key]
        return (value or original).encode()

    data = templates.read(target)
    if target.endswith(PACKETS):
        header = struct.unpack_from('<I', data, 4)[0]
        output = bytearray(data[:header])
        for offset in range(8, header, 4):
            record = struct.unpack_from('<I', data, offset)[0]
            end = (struct.unpack_from('<I', data, offset + 4)[0] & 0x1fffffff
                   if offset + 4 < header else len(data))
            block = data[record & 0x1fffffff:end]
            flags = record & 0xe0000000
            member = f'{target}#{(offset - 8) // 4}'
            # Two untouched members in the reference use their original LZW encoding.
            preserved = 'preserved/' + member
            if preserved in templates.NameToInfo and not any(k.startswith('fit:' + member + ':') for k in expected):
                block = templates.read(preserved)
                flags = 2 << 29
            elif not flags:
                block = SLOT.sub(replace, block)
            struct.pack_into('<I', output, offset, flags | len(output))
            output.extend(block)
        if output[:4] != b'\xce\xfa\xed\xfe':
            struct.pack_into('<I', output, 0, sum(memoryview(output)[4:]) & 0xffffffff)
        data = bytes(output)
    else:
        data = SLOT.sub(replace, data)
        if target.endswith('.csv'):
            for line in data.splitlines():
                if len(line) > 508 and line.partition(b',')[0].strip().isdigit():
                    raise ValueError(f'Component line exceeds 508 bytes: {line[:40]!r}')
    if missing := set(expected) - seen:
        raise ValueError(f'Missing template fields: {sorted(missing)[:4]}')
    return data
