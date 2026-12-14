"""Build the Darkest Hours localization ZIP from the PO, indexed PNGs and game templates."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import zipfile

from scripts import art, translations

ROOT = Path(__file__).resolve().parent
NAME = 'MCG-Darkest-Hours-zh-CN.zip'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(doc):
    return (json.dumps(doc, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def safe_path(value):
    for part in value.split('/'):
        if (part in ('', '.', '..', '.DS_Store', '__MACOSX') or part.endswith((' ', '.'))
                or re.search(r'[\x00-\x1f\\:*?"<>|]', part)
                or re.match(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)', part, re.I)):
            raise ValueError(f'Unsafe resource path: {value}')
    return value


def assemble(root):
    assets = root / 'assets'
    def read(name):
        return json.loads((assets / name).read_bytes())

    doc = read('manifest.json')
    if (doc['protocol'], doc['version']) != ('mcg-localization', 1):
        raise ValueError('Unsupported localization manifest')
    rows, edits, targets = translations.translations(root / 'mcg.zh_CN.po', read('catalog.json'))
    images = {}
    paths = set()
    for entry in doc['resources']:
        if not entry['path'].endswith(('.gif', '.shp', '.tga')):
            continue
        frames = {}
        for frame, name in art.image_paths(entry):
            path = root / 'images' / safe_path(name)
            if not name.isascii() or path in paths or frame in frames:
                raise ValueError(f'Invalid or duplicate PNG path: {name}')
            frames[frame] = path
            paths.add(path)
        images[entry['path']] = frames
    files = {p for p in (root / 'images').rglob('*') if p.suffix.lower() == '.png'}
    if files != paths:
        raise ValueError(f'Missing or unmapped PNG: {next(iter(files ^ paths))}')

    numbered = [{'id': int(key.split(':')[-1]), 'original': original, 'translation': value}
                for key, (original, value) in edits.items() if key.startswith('mcx:')]
    entries = doc['resources']
    for target, source in read('optional-sources.json').items():
        if target in targets:
            entries.append(dict(kind='file', target=target, provenance=[source], path='replacements/' + target))

    payloads = {}
    declared = []
    with (zipfile.ZipFile(assets / 'text-templates.zip') as text,
          zipfile.ZipFile(assets / 'art-templates.zip') as pictures):
        for entry in entries:
            name = safe_path(entry['path'])
            kind = entry['kind']
            if kind in ('license', 'addition'):
                data = (assets / name).read_bytes()
            elif kind == 'strings':
                if not numbered:
                    continue
                data = encode({'entries': numbered})
            elif name in images:
                data = art.render(pictures, entry, images[name])
            else:
                target = entry['target']
                if target not in targets:
                    continue
                keys = targets.pop(target)
                data = translations.render(text, target, rows, keys)
                # Match the field order used in the original manifest.
                entry = dict(kind='file', target=target, provenance=entry['provenance'], text_ids=keys, path=name)
            if name in payloads:
                raise ValueError(f'Duplicate payload: {name}')
            payloads[name] = data
            entry['sha256'] = sha(data)
            declared.append(entry)
    if targets:
        raise ValueError(f'Unmapped resources: {list(targets)[:3]}')
    doc['resources'] = declared
    payloads['manifest.json'] = encode(doc)
    print(f'{len(rows)} PO entries, {len(edits)} translations, {len(paths)} PNGs, {len(declared)} resources')
    return payloads


def verify(path):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(set(n.lower() for n in names)) != len(names):
            raise ValueError('Duplicate archive name')
        doc = json.loads(archive.read('manifest.json'))
        declared = {'manifest.json'}
        logical = set()
        for entry in doc['resources']:
            name = safe_path(entry['path'])
            if name in declared or sha(archive.read(name)) != entry['sha256']:
                raise ValueError(f'Duplicate payload or SHA-256 mismatch: {name}')
            declared.add(name)
            kind = entry['kind']
            if kind == 'file':
                target = safe_path(entry['target']).lower()
                if target.endswith('.sav') or target.split('/')[-1] in ('prefs.cfg', 'registry.cfg', 'system.cfg'):
                    raise ValueError(f'Persistent file cannot be localized: {target}')
            elif kind == 'packet':
                target = (safe_path(entry['container']).lower(), entry['member'])
            elif kind == 'strings':
                target = entry['table']
            elif kind == 'addition':
                target = entry['role']
            elif kind == 'license':
                continue
            else:
                raise ValueError(f'Unknown resource kind: {kind}')
            if (kind, target) in logical:
                raise ValueError(f'Duplicate target: {target}')
            logical.add((kind, target))
        if declared != set(names):
            raise ValueError('Archive inventory differs from manifest')


def build(root, output, check=False, reference=None):
    payloads = assemble(root)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        tmp = Path(folder) / NAME
        with zipfile.ZipFile(tmp, 'w') as archive:
            for name, data in sorted(payloads.items()):
                item = zipfile.ZipInfo(name, (2026, 11, 30, 0, 0, 0))
                item.create_system = 0  # Preserve the historical ZIP header on Unix as well.
                item.external_attr = 0o100644 << 16
                archive.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        verify(tmp)
        digest = sha(tmp.read_bytes())
        if reference:
            with zipfile.ZipFile(reference) as baseline:
                different = set(baseline.namelist()) ^ payloads.keys()
                different.update(n for n in baseline.namelist() if n in payloads and baseline.read(n) != payloads[n])
                if different:
                    raise ValueError(f'{len(different)} differing members: {sorted(different)[:8]}')
            if reference.read_bytes() != tmp.read_bytes():
                raise ValueError('All member contents match but ZIP bytes differ. Check Python/zlib version.')
        if check and digest != (root / 'reference.sha256').read_text('ascii').split()[0]:
            raise ValueError(f'ZIP differs from the original release: {digest}')
        tmp.replace(output)
        sidecar = output.with_suffix('.zip.sha256')
        sidecar.write_bytes(f'{digest}  {output.name}\n'.encode('utf-8'))
        print(f'{output}\nSHA-256 {digest}')
        return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / NAME)
    parser.add_argument('--check', action='store_true', help='Require an exact match to reference.sha256')
    parser.add_argument('--reference', type=Path, help='Compare every member and all ZIP bytes with a known ZIP')
    args = parser.parse_args()
    if args.output.suffix.lower() != '.zip' or (args.reference and args.output.resolve() == args.reference.resolve()):
        parser.error('Use a separate .zip output path')
    build(ROOT, args.output, args.check, args.reference)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        sys.exit(f'Build failed: {exc}')
