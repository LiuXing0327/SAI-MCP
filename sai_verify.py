"""Independent consistency check for .sai v1: decrypt whole volume, verify checksums, chains, FAT."""
import struct, sys

PAGE = 4096

def load_plain(path):
    with open(path, 'rb') as f:
        raw = f.read()
    if len(raw) % PAGE or len(raw) < PAGE * 3:
        raise ValueError('bad size')
    n = len(raw) // PAGE
    pages = [bytearray(raw[i*PAGE:(i+1)*PAGE]) for i in range(n)]
    for p in range(n):
        if p % 512 == 0:
            # decrypt table
            prev = p & ~0x1FF
            buf = pages[p]
            for o in range(0, PAGE, 4):
                cur = struct.unpack_from('<I', buf, o)[0]
                x = prev ^ cur ^ keysum(prev)
                struct.pack_into('<I', buf, o, ((x << 16) | (x >> 16)) & 0xFFFFFFFF)
                prev = cur
        else:
            tb = p & ~0x1FF
            vec = struct.unpack_from('<I', pages[tb], (p-tb)*8)[0]
            prev = vec; buf = pages[p]
            for o in range(0, PAGE, 4):
                cur = struct.unpack_from('<I', buf, o)[0]
                v = (cur - (prev ^ keysum(prev))) & 0xFFFFFFFF
                struct.pack_into('<I', buf, o, v); prev = cur
    return pages

def keysum(v):
    from sai_core import USER_KEY
    return (USER_KEY[v & 255] + USER_KEY[(v>>8)&255] + USER_KEY[(v>>16)&255] + USER_KEY[(v>>24)&255]) & 0xFFFFFFFF

def cksum(buf, start=0):
    s = 0
    for o in range(start, PAGE, 4):
        s = (((s << 1) | (s >> 31)) & 0xFFFFFFFF) ^ struct.unpack_from('<I', buf, o)[0]
    return s | 1

def verify(path):
    pages = load_plain(path); n = len(pages); errors = []
    # table self checks and data checksums
    for t in range(0, n, 512):
        tp = pages[t]
        if struct.unpack_from('<I', tp, 0)[0] != cksum(tp, 4):
            errors.append('table %d self-checksum mismatch' % t)
        for i in range(1, min(512, n - t)):
            b = t + i
            want, nxt = struct.unpack_from('<II', tp, i*8)
            if want == 0:
                continue
            if cksum(pages[b]) != want:
                errors.append('block %d checksum mismatch' % b)
    # VFS walk
    def nxt(b):
        tb = b & ~0x1FF
        return struct.unpack_from('<I', pages[tb], (b-tb)*8+4)[0]
    def read_chain(start, size):
        out = bytearray(); b = start; guard = 0
        while len(out) < size and b:
            if not (0 <= b < n):
                errors.append('block out of range at %d -> %d' % (start, b)); break
            out += pages[b]; b = nxt(b); guard += 1
            if guard > n: errors.append('chain too long at %d' % start); break
        return bytes(out[:size])
    def walk(block, path, seen):
        if block in seen: errors.append('dir cycle'); return
        seen.add(block)
        raw = bytearray(); b = block; guard = 0
        while b:
            if not (0 <= b < n):
                errors.append('dir block out of range at %s -> %d' % (path or '/', b)); break
            raw += pages[b]; b = nxt(b); guard += 1
            if guard > n:
                errors.append('dir chain too long at %s' % (path or '/')); break
        for j in range(len(raw)//64):
            e = raw[j*64:(j+1)*64]
            if struct.unpack_from('<I', e, 0)[0] == 0: break
            name = e[4:36].split(b'\0')[0].decode('gbk','replace')
            typ = e[38]; blk = struct.unpack_from('<I', e, 40)[0]; size = struct.unpack_from('<I', e, 44)[0]
            p = path + '/' + name
            if typ == 0x10:
                walk(blk, p, seen)
            else:
                d = read_chain(blk, size)
                if len(d) != size: errors.append('short file %s' % p)
    walk(2, '', set())
    sb = pages[1]
    if struct.unpack_from('<I', sb, 16)[0] != n: errors.append('superblock page count %d != %d' % (struct.unpack_from('<I', sb, 16)[0], n))
    print(path, 'pages', n, 'errors', len(errors))
    for e in errors[:10]: print('  ', e)
    return not errors

if __name__ == '__main__':
    ok = all(verify(p) for p in sys.argv[1:])
    sys.exit(0 if ok else 1)
