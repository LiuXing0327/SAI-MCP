"""Layer codec for PaintTool SAI v1 (.sai): raster tiles, RLE, blend tags, PSD export."""
import struct
from PIL import Image

from sai_core import truncate_gbk

BLEND_TO_BYTES = {
    'pass': b'ssap', 'normal': b'mron', 'multiply': b' lum', 'screen': b'nrcs',
    'overlay': b'revo', 'luminosity': b' dda', 'shade': b' bus',
    'lumishade': b'bsda', 'binary': b'nibc',
}
BYTES_TO_BLEND = {v: k for k, v in BLEND_TO_BYTES.items()}

_PSD_BLEND_MAP = {
    'normal': b'norm',
    'multiply': b'mul ',
    'screen': b'scrn',
    'overlay': b'over',
    'pass': b'pass',
}

def _u16(b, o): return struct.unpack_from('<H', b, o)[0]
def _u32(b, o): return struct.unpack_from('<I', b, o)[0]

def parse_layer(data):
    d = data
    if len(d) < 37:
        raise ValueError('layer header too short (%d bytes)' % len(d))
    ln = {
        'type': _u32(d, 0), 'id': _u32(d, 4), 'x': struct.unpack_from('<i', d, 8)[0],
        'y': struct.unpack_from('<i', d, 12)[0], 'w': _u32(d, 16), 'h': _u32(d, 20),
        'unk18': _u32(d, 24), 'opacity': d[28], 'visible': d[29], 'preserve': d[30],
        'clipping': d[31], 'unk1c': d[32], 'blend': bytes(d[33:37]),
        'streams': [],
    }
    o = 37
    while o + 4 <= len(d):
        tag = bytes(d[o:o+4])
        if tag == b'\0\0\0\0':
            o += 4
            break
        if o + 8 > len(d):
            raise ValueError('truncated layer stream header')
        sz = _u32(d, o+4)
        if o + 8 + sz > len(d):
            raise ValueError('truncated layer stream payload')
        ln['streams'].append((tag, bytes(d[o+8:o+8+sz])))
        o += 8 + sz
    ln['payload'] = bytes(d[o:])
    return ln

def build_layer(ln):
    out = bytearray()
    out += struct.pack('<IIiiII', ln['type'], ln['id'], ln['x'], ln['y'], ln['w'], ln['h'])
    out += struct.pack('<I', ln['unk18'])
    out += bytes([ln['opacity'] & 0xFF, ln['visible'] & 1, ln['preserve'] & 1,
                  ln['clipping'] & 1, ln['unk1c'] & 0xFF])
    out += ln['blend'][:4].ljust(4, b'\0')
    for tag, data in ln['streams']:
        out += tag + struct.pack('<I', len(data)) + data
    out += b'\0\0\0\0'
    out += ln['payload']
    return bytes(out)

def layer_name(ln):
    for tag, data in ln['streams']:
        if tag == b'eman':
            return data.split(b'\0')[0].decode('gbk', 'replace')
    return ''

def set_layer_name(ln, name):
    for i, (tag, data) in enumerate(ln['streams']):
        if tag == b'eman':
            raw = truncate_gbk(name, max(0, len(data) - 1))
            ln['streams'][i] = (tag, raw.ljust(len(data), b'\0'))
            return
    raw = truncate_gbk(name, 255)
    ln['streams'].insert(0, (b'eman', raw.ljust(256, b'\0')))

# ---------------- PackBits ----------------
def rle_decode(src, count=1024):
    out = bytearray(count); w = 0; i = 0; n = len(src)
    while w < count and i < n:
        L = src[i]; i += 1
        if L == 128:
            continue
        if L < 128:
            ln = min(L + 1, count - w, n - i)
            out[w:w+ln] = src[i:i+ln]; i += ln; w += ln
        else:
            if i >= n:
                break
            ln = min(257 - L, count - w); v = src[i]; i += 1
            out[w:w+ln] = bytes([v]) * ln; w += ln
    return out

def rle_encode(data):
    out = bytearray(); i = 0; n = len(data)
    while i < n:
        j = i
        while j + 1 < n and data[j+1] == data[i] and j - i < 127:
            j += 1
        run = j - i + 1
        if run >= 3:
            out.append(257 - run); out.append(data[i]); i = j + 1
        else:
            start = i; i += 1
            while i < n and i - start < 128:
                if i + 2 < n and data[i] == data[i+1] == data[i+2]:
                    break
                i += 1
            lit = data[start:i]
            out.append(len(lit) - 1); out += lit
    return bytes(out)

def decode_layer_image(ln):
    w, h = ln['w'], ln['h']
    if w % 32 or h % 32:
        raise ValueError('layer bounds must be multiples of 32 (got %dx%d)' % (w, h))
    tx, ty = w // 32, h // 32
    d = ln['payload']
    if len(d) < tx * ty:
        raise ValueError('layer tile bitmap truncated')
    bm = d[:tx*ty]; p = tx * ty
    img = bytearray(w * h * 4)
    for y in range(ty):
        for x in range(tx):
            if not bm[y*tx + x]:
                continue
            chans = []
            for c in range(8):
                if p + 2 > len(d):
                    raise ValueError('layer tile stream length truncated')
                sz = _u16(d, p); p += 2
                if sz == 0:
                    break
                if p + sz > len(d):
                    raise ValueError('layer tile stream data truncated')
                chans.append(rle_decode(d[p:p+sz])); p += sz
            tile = bytearray(1024 * 4)
            for c, ch in enumerate(chans[:4]):
                tile[c::4] = ch
            for yy in range(32):
                row = ((y*32 + yy) * w + x*32) * 4
                so = yy * 128
                for xx in range(32):
                    b, g, r, a = tile[so+xx*4:so+xx*4+4]
                    if a and a != 255:
                        r = min(255, round(r * 255 / a)); g = min(255, round(g * 255 / a)); b = min(255, round(b * 255 / a))
                    img[row+xx*4:row+xx*4+4] = bytes((r, g, b, a))
    return Image.frombytes('RGBA', (w, h), bytes(img))

def encode_layer_payload(img, w, h):
    """RGBA straight-alpha PIL image -> SAI tile payload (8 streams per active tile)."""
    if img.size != (w, h):
        raise ValueError('image size %s != layer bounds (%d,%d)' % (img.size, w, h))
    if w % 32 or h % 32:
        raise ValueError('layer bounds must be multiples of 32 (got %dx%d)' % (w, h))
    rgba = img.convert('RGBA').tobytes()
    tx, ty = w // 32, h // 32
    bm = bytearray(tx * ty)
    tiles = bytearray()
    for y in range(ty):
        for x in range(tx):
            planes = [bytearray(1024) for _ in range(4)]
            any_nz = False
            for yy in range(32):
                for xx in range(32):
                    so = ((y*32 + yy) * w + x*32 + xx) * 4
                    r, g, b, a = rgba[so:so+4]
                    if a == 0 and r == 0 and g == 0 and b == 0:
                        continue
                    any_nz = True
                    k = yy * 32 + xx
                    planes[0][k] = (b * a + 127) // 255  # premultiplied B
                    planes[1][k] = (g * a + 127) // 255
                    planes[2][k] = (r * a + 127) // 255
                    planes[3][k] = a
            if not any_nz:
                continue
            bm[y*tx + x] = 1
            for pl in range(8):
                data = planes[pl] if pl < 4 else bytes(1024)  # extra 4: zeroed
                enc = rle_encode(data)
                if len(enc) > 0x800:
                    raise ValueError('RLE stream too large')
                tiles += struct.pack('<H', len(enc)) + enc
    return bytes(bm) + bytes(tiles)

def apply_opacity(image, opacity):
    """Bake a layer's effective opacity into a freshly decoded RGBA image."""
    if opacity < 100:
        image.putalpha(image.getchannel('A').point(lambda a: a * opacity // 100))


def merge_rasters(layers, name):
    """Flatten a bottom-to-top raster stack, including pixels outside the canvas."""
    for layer in layers:
        if layer['type'] != 3 or not layer['visible'] or layer['clipping'] or layer['blend'] != BLEND_TO_BYTES['normal']:
            raise ValueError("layer %d must be a visible, unclipped normal raster layer" % layer['id'])
        if layer['opacity'] > 100 or not layer['w'] or not layer['h']:
            raise ValueError("invalid opacity or dimensions for layer %d" % layer['id'])
    x = min(layer['x'] for layer in layers)
    y = min(layer['y'] for layer in layers)
    w = max(layer['x'] + layer['w'] for layer in layers) - x
    h = max(layer['y'] + layer['h'] for layer in layers) - y
    w, h = (w + 31) // 32 * 32, (h + 31) // 32 * 32
    if w * h > 32_000_000:
        raise ValueError("merged layer exceeds 32 million pixels")
    result = Image.new('RGBA', (w, h))
    for layer in layers:
        image = decode_layer_image(layer)
        apply_opacity(image, layer['opacity'])
        result.alpha_composite(image, (layer['x'] - x, layer['y'] - y))

    merged = dict(layers[0], x=x, y=y, w=w, h=h, opacity=100,
                  streams=list(layers[0]['streams']), payload=encode_layer_payload(result, w, h))
    if name:
        set_layer_name(merged, name)
    return merged


# ---------------- PSD ----------------
def write_psd(path, doc, layers_meta):
    """Writes a minimal PSD with one raster layer per entry.
    layers_meta: list of dicts {name, image(PIL RGBA), x, y, [opacity(0..100), visible(bool), blend(str)]}
    in bottom-to-top order.
    """
    W, H = doc.canvas_size()
    records = bytearray(); chan_data = bytearray()
    for l in layers_meta:
        im = l['image']; w, h = im.size; left, top = l['x'], l['y']
        right, bottom = left + w, top + h
        opacity = max(0, min(100, int(l.get('opacity', 100))))
        visible = bool(l.get('visible', True))
        blend_key = _PSD_BLEND_MAP.get(str(l.get('blend', 'normal')).lower(), b'norm')
        px = im.convert('RGBA').tobytes()
        planes = [bytearray(w*h) for _ in range(4)]
        for i in range(w*h):
            r, g, b, a = px[i*4:i*4+4]
            planes[0][i] = r; planes[1][i] = g; planes[2][i] = b; planes[3][i] = a
        rec = bytearray()
        rec += struct.pack('>iiii', top, left, bottom, right)
        rec += struct.pack('>H', 4)
        for cid, pl in zip((0, 1, 2, -1), planes):
            rec += struct.pack('>hI', cid, 2 + w*h)
        rec += b'8BIM' + blend_key
        flags = 0 if visible else 0x02
        rec += bytes([round(opacity * 255 / 100), 0, flags, 0])
        extra = bytearray()
        extra += struct.pack('>I', 0)  # mask
        extra += struct.pack('>I', 0)  # blending ranges
        raw_name = l['name']
        nm = raw_name.encode('latin1', 'replace')[:255]
        pascal = bytes([len(nm)]) + nm
        while len(pascal) % 4: pascal += b'\0'
        extra += pascal
        if any(ord(ch) > 127 for ch in raw_name):
            u16 = raw_name.encode('utf-16-be')
            luni = struct.pack('>I', len(u16) // 2) + u16
            while len(luni) % 4:
                luni += b'\0'
            extra += b'8BIM' + b'luni' + struct.pack('>I', len(luni)) + luni
        rec += struct.pack('>I', len(extra)) + extra
        records += rec
        for pl in planes:
            chan_data += b'\0\0' + bytes(pl)
    layer_info = struct.pack('>h', len(layers_meta)) + bytes(records) + bytes(chan_data)
    if len(layer_info) % 2: layer_info += b'\0'
    layer_mask = struct.pack('>I', len(layer_info)) + layer_info + struct.pack('>I', 0)
    out = bytearray()
    out += b'8BPS' + struct.pack('>H', 1) + b'\0'*6 + struct.pack('>H', 3)
    out += struct.pack('>IIHH', H, W, 8, 3)
    out += struct.pack('>I', 0)  # color mode
    out += struct.pack('>I', 0)  # image resources
    out += struct.pack('>I', len(layer_mask)) + layer_mask
    # merged composite (respecting visibility and opacity)
    comp = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    for l in layers_meta:
        if not l.get('visible', True):
            continue
        lim = l['image'].convert('RGBA')
        op = max(0, min(100, int(l.get('opacity', 100))))
        if op < 100:
            a = lim.getchannel('A').point(lambda v: v * op // 100)
            lim.putalpha(a)
        tmp = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        tmp.paste(lim, (l['x'], l['y']))
        comp = Image.alpha_composite(comp, tmp)
    cb = comp.convert('RGB').tobytes()
    out += struct.pack('>H', 0)
    out += bytes(cb[0::3]) + bytes(cb[1::3]) + bytes(cb[2::3])
    with open(path, 'wb') as f:
        f.write(out)
