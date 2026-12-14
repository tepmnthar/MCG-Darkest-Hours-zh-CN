"""Convert the approved 8-bit indexed PNGs to Darkest Hours game resources."""
from pathlib import PurePosixPath
import struct
import zlib

MASK = bytes([0] * 255 + [1])
ALPHA = bytes([255] * 255 + [0])


def unfilter(raw, width, height):
    previous = bytes(width)
    output = bytearray()
    for start in range(0, height * (width + 1), width + 1):
        mode = raw[start]
        row = bytearray(raw[start + 1:start + width + 1])
        if mode > 4:
            raise ValueError('Unknown PNG row filter')
        if mode:
            for i in range(width):
                a, b, c = (row[i - 1] if i else 0), previous[i], (previous[i - 1] if i else 0)
                if mode == 4:
                    # Paeth predictor, with ties resolved left, above, upper-left.
                    p = a + b - c
                    delta = [abs(p - x) for x in (a, b, c)]
                    predictor = (a, b, c)[delta.index(min(delta))]
                else:
                    predictor = (a, b, (a + b) // 2)[mode - 1]
                row[i] = (row[i] + predictor) & 255
        output.extend(row)
        previous = row
    return bytes(output)


def png(path, size, palette, transparent=True):
    data = path.read_bytes()
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError(f'Invalid PNG: {path}')
    pos, compressed = 8, bytearray()
    chunks = {}
    while pos + 12 <= len(data):
        length, tag = struct.unpack_from('>I4s', data, pos)
        end = pos + 8 + length
        if end + 4 > len(data) or zlib.crc32(data[pos+4:end]) != struct.unpack_from('>I', data, end)[0]:
            raise ValueError(f'PNG checksum error: {path}')
        payload = data[pos+8:end]
        pos = end + 4
        if tag == b'IDAT':
            compressed.extend(payload)
        elif tag in chunks:
            raise ValueError(f'Duplicate PNG chunk {tag}: {path}')
        elif tag in (b'IHDR', b'PLTE', b'tRNS', b'IEND'):
            chunks[tag] = payload
        if tag == b'IEND':
            break
    w, h = size
    if chunks.get(b'IHDR') != struct.pack('>IIBBBBB', w, h, 8, 3, 0, 0, 0):
        raise ValueError(f'Expected {w}x{h} non-interlaced indexed 8-bit PNG: {path}')
    if chunks.get(b'PLTE') != palette or chunks.get(b'tRNS', b'') != (ALPHA if transparent else b''):
        raise ValueError(f'Preserve palette and transparency: {path}')
    decoder = zlib.decompressobj()
    expected = (w + 1) * h
    raw = decoder.decompress(compressed, expected + 1)
    if not decoder.eof or len(raw) != expected or chunks.get(b'IEND') != b'':
        raise ValueError(f'Invalid PNG data: {path}')
    return unfilter(raw, w, h)


def tga(template, path):
    w, h = struct.unpack_from('<HH', template, 12)
    palette = b''.join(template[i:i+3][::-1] for i in range(18, 786, 3))
    pixels = png(path, (w, h), palette)
    if pixels.translate(MASK) != template[786:786+w*h]:
        raise ValueError(f'TGA transparent area changed: {path}')
    return template[:786] + pixels + template[786+w*h:]


def gif(template, path):
    # The two art.pak GIFs have a single frame with a local 256-entry palette.
    size = struct.unpack_from('<HH', template, 6)
    pixels = png(path, size, template[23:791], transparent=False)
    stream = bytearray()
    bits = count = 0

    def emit(code, width):
        nonlocal bits, count
        bits |= code << count
        count += width
        while count >= 8:
            stream.append(bits & 255)
            bits >>= 8
            count -= 8

    emit(256, 9)
    table = {}
    prefix = pixels[0]
    width = 9
    for pixel in pixels[1:]:
        pair = (prefix, pixel)
        if pair in table:
            prefix = table[pair]
            continue
        emit(prefix, width)
        code = len(table) + 258
        if code == 1 << width:
            width += 1
        table[pair] = code
        prefix = pixel
    emit(prefix, width)
    if len(table) + 258 == 1 << width:
        width += 1
    emit(257, width)
    if count:
        stream.append(bits)
    blocks = [stream[i:i+255] for i in range(0, len(stream), 255)]
    return template[:792] + b''.join(bytes([len(b)]) + b for b in blocks) + b'\0;'


def shape(template, frames, palette):
    count = struct.unpack_from('<I', template, 4)[0]
    if sorted(frames) != list(range(count)):
        raise ValueError('Incomplete SHP frame set')
    output = bytearray(template[:8] + bytes(count * 8))
    for i in range(count):
        struct.pack_into('<I', output, 8 + 8*i, len(output))
        h, w, hy, hx, l, t, r, b = struct.unpack_from('<HHhhiiii', template, 8 + 24*i)
        pixels = png(frames[i], (w, h), palette)
        left, top, right, bottom = l + hx, t + hy, r + hx, b + hy
        for y in range(h):
            row = pixels[y*w:(y+1)*w]
            solid = row.strip(b'\xff')
            if solid:
                x = len(row) - len(row.lstrip(b'\xff'))
                left, right = min(left, x), max(right, x + len(solid) - 1)
                top, bottom = min(top, y), max(bottom, y)
        output.extend(struct.pack('<HHhhiiii', h, w, hy, hx, left-hx, top-hy, right-hx, bottom-hy))
        for y in range(top, bottom + 1):
            x = left
            while x <= right:
                first = x
                skip = pixels[y*w+x] == 255
                limit = min(right + 1, first + (255 if skip else 127))
                while x < limit and (pixels[y*w+x] == 255) == skip:
                    x += 1
                if skip:
                    output.extend((1, x-first))
                else:
                    output.append(2*(x-first)+1)
                    output.extend(pixels[y*w+first:y*w+x])
            output.append(0)
    return bytes(output)


def image_paths(entry):
    """Use the game's logical target, independent of the payload's ZIP path."""
    if entry['kind'] == 'packet':
        target = PurePosixPath(entry['container']) / str(entry['member'])
    else:
        target = PurePosixPath(entry['target']).with_suffix('')
    for source in entry['provenance']:
        frame = source['frame']
        suffix = '' if frame is None else f'__frame{frame:03d}'
        yield frame, f'{target}{suffix}.png'


def render(templates, entry, frames):
    template = templates.read(entry['path'])
    if entry['path'].endswith('.shp'):
        return shape(template, frames, templates.read('shape.pal'))
    convert = gif if entry['path'].endswith('.gif') else tga
    return convert(template, frames[None])
