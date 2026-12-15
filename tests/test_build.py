"""Integration tests against a separate copy of all editable inputs."""
import json
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
import zipfile
import zlib

import build

ROOT = build.ROOT


def modify_png(path):
    """Change one opaque pixel in an approved filter-0 PNG fixture."""
    data = path.read_bytes()
    pos = data.index(b'IDAT')
    size = struct.unpack_from('>I', data, pos - 4)[0]
    width = struct.unpack_from('>I', data, 16)[0]
    raw = bytearray(zlib.decompress(data[pos+4:pos+4+size]))
    i = next(i for i, x in enumerate(raw) if i % (width + 1) and x < 255)
    raw[i] = (raw[i] + 1) % 255
    chunk = b'IDAT' + zlib.compress(raw)
    path.write_bytes(data[:pos-4] + struct.pack('>I', len(chunk)-4) + chunk
                     + struct.pack('>I', zlib.crc32(chunk)) + data[pos+size+8:])


class Packaging(unittest.TestCase):
    def test_reference(self):
        with tempfile.TemporaryDirectory() as td:
            build.build(ROOT, Path(td) / 'test.zip', check=True)

    def test_edits_and_failure(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / '汉化 测试'
            for name in ('assets', 'images'):
                shutil.copytree(ROOT / name, folder / name)
            po = folder / 'mcg.zh_CN.po'
            shutil.copyfile(ROOT / po.name, po)
            data = po.read_text(encoding='utf-8-sig')

            def edit(key, translation):
                nonlocal data
                start = data.index('msgstr ', data.index(f'msgctxt "{key}"'))
                stop = data.index('\n', start)
                data = data[:start] + 'msgstr ' + json.dumps(translation, ensure_ascii=False) + data[stop:]

            edit('mcx:string:109', '远距离')
            edit('mcx:string:10', '任务中阵亡')
            edit('component:100:abbr', '测试短名')
            edit('component:100:description', '测试说明')
            edit('fit:data/iface/mechrep.fit:box0:name', '测试头部')
            edit('fit:data/objects/object2.pak#405:general:name', '测试坦克')
            edit('mission:data/savegame/arena.mpk#1:paragraph:001', '测试竞技场')
            edit('mission:data/missions/0784c9c0_82c8_11d4_9b42_f1eccbbfe54b.txt:paragraph:008', '%fc6测试支援%n')
            po.write_bytes(data.encode())
            for name in ('mm_ssh00.png', 'art.pak/16.png', 'lose__frame000.png'):
                modify_png(folder / 'images/data/art' / name)
            output = folder / 'out.zip'
            build.build(folder, output)
            with zipfile.ZipFile(output) as z:
                table = json.loads(z.read('replacements/mcx/strings.json'))['entries']
                numbered = {x['id']: x['translation'] for x in table}
                self.assertEqual(numbered[109], '远距离')
                self.assertEqual(numbered[10], '任务中阵亡')
                for name, value in [('objects/compbas.csv', '测试短名'), ('objects/desc.fit', '测试说明'),
                                    ('iface/mechrep.fit', '测试头部'), ('objects/object2.pak', '测试坦克'),
                                    ('savegame/arena.mpk', '测试竞技场'),
                                    ('missions/0784c9c0_82c8_11d4_9b42_f1eccbbfe54b.txt', '测试支援')]:
                    self.assertIn(value.encode(), z.read('replacements/data/' + name))
                for name in ('mm_ssh00.tga', 'art.pak/16.gif', 'lose.shp'):
                    self.assertNotEqual(build.sha(z.read('replacements/data/art/' + name)),
                                        self.original_hashes[name])
                # This member originally shared a PNG with lose.shp, but has its own game path.
                self.assertEqual(build.sha(z.read('replacements/data/art/art.pak/48.shp')),
                                 self.original_hashes['art.pak/48.shp'])
            previous = output.read_bytes()
            edit('component:100:abbr', 'invalid,field')
            po.write_bytes(data.encode())
            with self.assertRaisesRegex(ValueError, 'component:100:abbr'):
                build.build(folder, output)
            self.assertEqual(output.read_bytes(), previous)

    @classmethod
    def setUpClass(cls):
        cls.original_hashes = json.loads((ROOT / 'tests/art-hashes.json').read_bytes())


if __name__ == '__main__':
    unittest.main()
