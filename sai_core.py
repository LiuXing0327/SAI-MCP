"""PaintTool SAI v1 (.sai) container reader/writer (block cipher + VFS + layers)."""
import os, struct, tempfile, time
from dataclasses import dataclass, field
from typing import Optional

PAGE = 4096
ROOT_BLOCK = 2
SUPERBLOCK_BLOCK = 1
FILE_FLAG = 0x80000000

USER_KEY = [
    0x9913D29E, 0x83F58D3D, 0xD0BE1526, 0x86442EB7, 0x7EC69BFB, 0x89D75F64, 0xFB51B239, 0xFF097C56,
    0xA206EF1E, 0x973D668D, 0xC383770D, 0x1CB4CCEB, 0x36F7108B, 0x40336BCD, 0x84D123BD, 0xAFEF5DF3,
    0x90326747, 0xCBFFA8DD, 0x25B94703, 0xD7C5A4BA, 0xE40A17A0, 0xEADAE6F2, 0x6B738250, 0x76ECF24A,
    0x6F2746CC, 0x9BF95E24, 0x1ECA68C5, 0xE71C5929, 0x7817E56C, 0x2F99C471, 0x395A32B9, 0x61438343,
    0x5E3E4F88, 0x80A9332C, 0x1879C69F, 0x7A03D354, 0x12E89720, 0xF980448E, 0x03643576, 0x963C1D7B,
    0xBBED01D6, 0xC512A6B1, 0x51CB492B, 0x44BADEC9, 0xB2D54BC1, 0x4E7C2893, 0x1531C9A3, 0x43A32CA5,
    0x55B25A87, 0x70D9FA79, 0xEF5B4AE3, 0x8AE7F495, 0x923A8505, 0x1D92650C, 0xC94A9A5C, 0x27D4BB14,
    0x1372A9F7, 0x0C19A7FE, 0x64FA1A53, 0xF1A2EB6D, 0x9FEB910F, 0x4CE10C4E, 0x20825601, 0x7DFC98C4,
    0xA046C808, 0x8E90E7BE, 0x601DE357, 0xF360F37C, 0x00CD6F77, 0xCC6AB9D4, 0x24CC4E78, 0xAB1E0BFC,
    0x6A8BC585, 0xFD70ABF0, 0xD4A75261, 0x1ABF5834, 0x45DCFE17, 0x5F67E136, 0x948FD915, 0x65AD9EF5,
    0x81AB20E9, 0xD36EAF42, 0x0F7F45C7, 0x1BAE72D9, 0xBE116AC6, 0xDF58B4D5, 0x3F0B960E, 0xC2613F98,
    0xB065F8B0, 0x6259F975, 0xC49AEE84, 0x29718963, 0x0B6D991D, 0x09CF7A37, 0x692A6DF8, 0x67B68B02,
    0x2E10DBC2, 0x6C34E93C, 0xA84B50A1, 0xAC6FC0BB, 0x5CA6184C, 0x34E46183, 0x42B379A9, 0x79883AB6,
    0x08750921, 0x35AF2B19, 0xF7AA886A, 0x49F281D3, 0xA1768059, 0x14568CFD, 0x8B3625F6, 0x3E1B2D9D,
    0xF60E14CE, 0x1157270A, 0xDB5C7EB3, 0x738A0AFA, 0x19C248E5, 0x590CBD62, 0x7B37C312, 0xFC00B148,
    0xD808CF07, 0xD6BD1C82, 0xBD50F1D8, 0x91DEA3B8, 0xFA86B340, 0xF5DF2A80, 0x9A7BEA6E, 0x1720B8F1,
    0xED94A56B, 0xBF02BE28, 0x0D419FA8, 0x073B4DBC, 0x829E3144, 0x029F43E1, 0x71E6D51F, 0xA9381F09,
    0x583075E0, 0xE398D789, 0xF0E31106, 0x75073EB5, 0x5704863E, 0x6EF1043B, 0xBC407F33, 0x8DBCFB25,
    0x886C8F22, 0x5AF4DD7A, 0x2CEACA35, 0x8FC969DC, 0x9DB8D6B4, 0xC65EDC2F, 0xE60F9316, 0x0A84519A,
    0x3A294011, 0xDCF3063F, 0x41621623, 0x228CB75B, 0x28E9D166, 0xAE631B7F, 0x06D8C267, 0xDA693C94,
    0x54A5E860, 0x7C2170F4, 0xF2E294CB, 0x5B77A0F9, 0xB91522A6, 0xEC549500, 0x10DD78A7, 0x3823E458,
    0x77D3635A, 0x018E3069, 0xE039D055, 0xD5C341BF, 0x9C2400EA, 0x85C0A1D1, 0x66059C86, 0x0416FF1A,
    0xE27E05C8, 0xB19C4C2D, 0xFE4DF58F, 0xD2F0CE2A, 0x32E013C0, 0xEED637D7, 0xE9FEC1E8, 0xA4890DCA,
    0xF4180313, 0x7291738C, 0xE1B053A2, 0x9801267E, 0x2DA15BDB, 0xADC4DA4F, 0xCF95D474, 0xC0265781,
    0x1F226CED, 0xA7472952, 0x3C5F0273, 0xC152BA68, 0xDD66F09B, 0x93C7EDCF, 0x4F147404, 0x3193425D,
    0x26B5768A, 0x0E683B2E, 0x952FDF30, 0x2A6BAE46, 0xA3559270, 0xB781D897, 0xEB4ECB51, 0xDE49394D,
    0x483F629C, 0x2153845E, 0xB40D64E2, 0x47DB0ED0, 0x302D8E4B, 0x4BF8125F, 0x2BD2B0AC, 0x3DC836EC,
    0xC7871965, 0xB64C5CDE, 0x9EA8BC27, 0xD1853490, 0x3B42EC6F, 0x63A4FD91, 0xAA289D18, 0x4D2B1E49,
    0xB8A060AD, 0xB5F6C799, 0x6D1F7D1C, 0xBA8DAAE6, 0xE51A0FC3, 0xD94890E7, 0x167DF6D2, 0x879BCD41,
    0x5096AC1B, 0x05ACB5DA, 0x375D24EE, 0x7F2EB6AA, 0xA535F738, 0xCAD0AD10, 0xF8456E3A, 0x23FD5492,
    0xB3745532, 0x53C1A272, 0x469DFCDF, 0xE897BF7D, 0xA6BBE2AE, 0x68CE38AF, 0x5D783D0B, 0x524F21E4,
    0x4A257B31, 0xCE7A07B2, 0x562CE045, 0x33B708A4, 0x8CEE8AEF, 0xC8FB71FF, 0x74E52FAB, 0xCDB18796,
]

def truncate_gbk(text: str, max_bytes: int) -> bytes:
    """Encode text in GBK without splitting multibyte characters."""
    if max_bytes <= 0:
        return b''
    out = bytearray()
    for ch in text:
        enc = ch.encode('gbk', 'replace')
        if len(out) + len(enc) > max_bytes:
            break
        out += enc
    return bytes(out)

def _u16(b, o): return struct.unpack_from('<H', b, o)[0]
def _u32(b, o): return struct.unpack_from('<I', b, o)[0]
def _i32(b, o): return struct.unpack_from('<i', b, o)[0]
def _u64(b, o): return struct.unpack_from('<Q', b, o)[0]

def _rotl(v, n):
    n &= 31
    return ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF

def _keysum(v):
    return (USER_KEY[v & 0xFF] + USER_KEY[(v >> 8) & 0xFF]
            + USER_KEY[(v >> 16) & 0xFF] + USER_KEY[(v >> 24) & 0xFF]) & 0xFFFFFFFF

def decrypt_table(index, buf):
    prev = index & ~0x1FF
    for o in range(0, PAGE, 4):
        cur = _u32(buf, o)
        x = prev ^ cur ^ _keysum(prev)
        buf[o:o+4] = struct.pack('<I', _rotl(x, 16))
        prev = cur

def encrypt_table(index, buf):
    prev = index & ~0x1FF
    for o in range(0, PAGE, 4):
        p = _u32(buf, o)
        x = _rotl(p, 16)  # inverse of rotl 16
        cur = x ^ prev ^ _keysum(prev)
        buf[o:o+4] = struct.pack('<I', cur)
        prev = cur

def decrypt_data(vec, buf):
    prev = vec
    for o in range(0, PAGE, 4):
        cur = _u32(buf, o)
        p = (cur - (prev ^ _keysum(prev))) & 0xFFFFFFFF
        buf[o:o+4] = struct.pack('<I', p)
        prev = cur

def encrypt_data(vec, buf):
    prev = vec
    for o in range(0, PAGE, 4):
        p = _u32(buf, o)
        cur = (p + (prev ^ _keysum(prev))) & 0xFFFFFFFF
        buf[o:o+4] = struct.pack('<I', cur)
        prev = cur

def block_checksum(buf, table=False):
    s = 0
    start = 4 if table else 0
    for o in range(start, PAGE, 4):
        s = (_rotl(s, 1) ^ _u32(buf, o)) & 0xFFFFFFFF
    return s | 1

@dataclass
class Node:
    name: str
    is_dir: bool = False
    children: list = field(default_factory=list)
    data: bytes = b''
    ts: int = 0
    unknown: int = 0
    flags: int = FILE_FLAG
    block: int = 0
    @property
    def size(self):
        if self.is_dir:
            return len(self.children) * 64
        return len(self.data)

class SaiDoc:
    def __init__(self):
        self.root = Node('', is_dir=True)
        self.superblock = None
        self.pages = []
        self.orig_pages = 0
        self.warnings = []

    # ---------- loading ----------
    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            raw = f.read()
        if len(raw) < PAGE * 3 or len(raw) % PAGE:
            raise ValueError('not a page-aligned SAI v1 container')
        doc = cls()
        n = len(raw) // PAGE
        doc.orig_pages = n
        pages = [bytearray(raw[i*PAGE:(i+1)*PAGE]) for i in range(n)]
        for i in range(n):
            if i % 512 == 0:
                decrypt_table(i, pages[i])
            else:
                tb = i & ~0x1FF
                vec = _u32(pages[tb], (i - tb) * 8)
                decrypt_data(vec, pages[i])
        doc.pages = pages
        doc.superblock = bytes(pages[SUPERBLOCK_BLOCK])
        doc.root = doc._read_dir(ROOT_BLOCK, '', set())
        return doc

    def _next_block(self, i):
        tb = i & ~0x1FF
        return _u32(self.pages[tb], (i - tb) * 8 + 4)

    def _read_file_bytes(self, block, size):
        out = bytearray(); b = block; guard = 0
        while len(out) < size and b:
            if not (0 <= b < len(self.pages)):
                raise ValueError('block index out of range: %d' % b)
            out += self.pages[b]
            b = self._next_block(b); guard += 1
            if guard > len(self.pages):
                raise ValueError('cycle in block chain')
        return bytes(out[:size])

    def _read_dir(self, block, prefix, seen):
        if block in seen:
            raise ValueError('cycle in directory')
        seen.add(block)
        raw = bytearray(); b = block; guard = 0
        while b:
            if not (0 <= b < len(self.pages)):
                raise ValueError('directory block out of range: %d' % b)
            raw += self.pages[b]; b = self._next_block(b); guard += 1
            if guard > len(self.pages):
                raise ValueError('cycle in directory block chain')
        node = Node(prefix.rsplit('/', 1)[-1] or '', is_dir=True)
        for j in range(len(raw) // 64):
            e = raw[j*64:(j+1)*64]
            flags = _u32(e, 0)
            if flags == 0:
                break
            name = e[4:36].split(b'\0')[0].decode('gbk', 'replace')
            typ = e[38]
            n = Node(name, is_dir=(typ == 0x10), ts=_u64(e, 48),
                     unknown=_u64(e, 56), flags=flags, block=_u32(e, 40))
            if n.is_dir:
                n.children = self._read_dir_child(n.block, prefix + '/' + name, seen)
            else:
                n.data = self._read_file_bytes(n.block, _u32(e, 44))
            node.children.append(n)
        return node

    def _read_dir_child(self, block, path, seen):
        d = self._read_dir(block, path, seen)
        d.name = path.rsplit('/', 1)[-1]; d.is_dir = True
        return d.children

    # ---------- tree helpers ----------
    def iter_nodes(self, node=None, prefix=''):
        node = node or self.root
        for c in node.children:
            p = prefix + '/' + c.name
            yield c, p
            if c.is_dir:
                yield from self.iter_nodes(c, p)

    def find(self, path):
        node = self.root
        for part in [p for p in path.split('/') if p]:
            hit = next((c for c in node.children if c.name == part), None)
            if hit is None:
                return None
            node = hit
        return node

    def layers_dir(self):
        return self.find('/layers')

    # ---------- document-level helpers ----------
    def canvas_size(self):
        d = self.find('/canvas').data
        return _u32(d, 4), _u32(d, 8)

    def laytbl(self):
        d = self.find('/laytbl').data
        n = _u32(d, 0)
        out = []
        for i in range(n):
            o = 4 + i * 8
            out.append((_u32(d, o), _u16(d, o + 4), _u16(d, o + 6)))
        return out

    def set_laytbl(self, entries):
        d = bytearray(struct.pack('<I', len(entries)))
        for ident, typ, unk in entries:
            d += struct.pack('<IHH', ident, typ, unk)
        self.find('/laytbl').data = bytes(d)

    # ---------- saving ----------
    def save(self, path):
        self._build()
        abs_path = os.path.abspath(path)
        directory = os.path.dirname(abs_path) or '.'
        fd, tmp_path = tempfile.mkstemp(prefix='.sai_', suffix='.tmp', dir=directory)
        try:
            with os.fdopen(fd, 'wb') as f:
                for p in self.pages:
                    f.write(p)
            os.replace(tmp_path, abs_path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def to_bytes(self):
        self._build()
        return b''.join(bytes(p) for p in self.pages)

    def _fat_bytes(self, node):
        out = bytearray()
        for c in node.children:
            name = truncate_gbk(c.name, 31).ljust(32, b'\0')
            out += struct.pack('<I32s4BIIQQ', c.flags or FILE_FLAG, name, 0, 0,
                               0x10 if c.is_dir else 0x80, 0, c.block, c.size, c.ts, c.unknown)
            # flags offset 0, name 4, pad 36..39 (4B), block 40, size 44, ts 48, unk 56
        return bytes(out)

    def _build(self):
        # allocation plan: block1 superblock, block2.. root FAT, then depth-first files
        plan = {}       # block -> plaintext bytes
        nxt = {}        # block -> next block
        self._next_free = 1

        def alloc():
            i = self._next_free
            while i % 512 == 0:
                i += 1
            self._next_free = i + 1
            return i

        def alloc_chain(data):
            pages = [data[i:i+PAGE] for i in range(0, max(len(data), 1), PAGE)]
            idxs = [alloc() for _ in pages]
            for i, p in zip(idxs, pages):
                plan[i] = p.ljust(PAGE, b'\0')
            for a, b in zip(idxs, idxs[1:]):
                nxt[a] = b
            return idxs

        # reserve block 1 as superblock; block 2 must be root FAT
        assert alloc() == 1

        def dir_page_count(node):
            return max(1, (len(node.children) * 64 + PAGE - 1) // PAGE)

        # root FAT slots must be allocated first (block 2), content filled after children
        root_slots = [alloc() for _ in range(dir_page_count(self.root))]
        if root_slots[0] != 2:
            raise AssertionError('root FAT must start at block 2')
        for a, b in zip(root_slots, root_slots[1:]):
            nxt[a] = b
        nxt[root_slots[-1]] = 0
        nxt[1] = root_slots[0]

        def place(node):
            for c in node.children:
                if c.is_dir:
                    slots = [alloc() for _ in range(dir_page_count(c))]
                    for a, b in zip(slots, slots[1:]):
                        nxt[a] = b
                    nxt[slots[-1]] = 0
                    c.block = slots[0]
                    place(c)
                    fb = self._fat_bytes(c)
                    for idx in slots:
                        plan.setdefault(idx, b'\0' * PAGE)
                    for k, idx in enumerate(slots):
                        chunk = fb[k*PAGE:(k+1)*PAGE]
                        if chunk:
                            plan[idx] = chunk.ljust(PAGE, b'\0')
                else:
                    if c.data:
                        blocks = alloc_chain(c.data)
                        for a, b in zip(blocks, blocks[1:]):
                            nxt[a] = b
                        nxt[blocks[-1]] = 0
                        c.block = blocks[0]
                    else:
                        c.block = 0
        place(self.root)
        # now that child blocks are known, fill the root FAT content
        rfb = self._fat_bytes(self.root)
        for idx in root_slots:
            plan.setdefault(idx, b'\0' * PAGE)
        for k, idx in enumerate(root_slots):
            chunk = rfb[k*PAGE:(k+1)*PAGE]
            if chunk:
                plan[idx] = chunk.ljust(PAGE, b'\0')

        max_block = max(plan)
        n = max_block + 1
        # include trailing table block if it falls within range? tables only up to max_block
        tables = list(range(0, n, 512))
        n_tables = len(tables)
        if self.superblock is None or len(self.superblock) < 28:
            raise ValueError('missing or invalid superblock')
        sb = bytearray(self.superblock)
        struct.pack_into('<I', sb, 16, n)
        struct.pack_into('<I', sb, 20, n_tables * 512)
        struct.pack_into('<I', sb, 24, n - n_tables - 1)
        plan[1] = bytes(sb)

        pages = [bytearray(PAGE) for _ in range(n)]
        for i, p in plan.items():
            pages[i] = bytearray(p)
        # tables
        for t in tables:
            tp = bytearray(PAGE)
            for i in range(512):
                b = t + i
                if i == 0:
                    struct.pack_into('<II', tp, 0, 0, 4096)
                elif b in plan:
                    struct.pack_into('<II', tp, i*8, block_checksum(pages[b]), nxt.get(b, 0))
                else:
                    nb = b + 1
                    if nb % 512 == 0:
                        nb += 1
                    struct.pack_into('<II', tp, i*8, 0, nb)
            struct.pack_into('<I', tp, 0, block_checksum(tp, table=True))
            pages[t] = tp
        # encrypt: capture data vectors from plaintext tables first
        vecs = {}
        for i in range(n):
            if i % 512:
                tb = i & ~0x1FF
                vecs[i] = _u32(pages[tb], (i - tb) * 8)
        for i in range(n):
            if i % 512 == 0:
                encrypt_table(i, pages[i])
            else:
                encrypt_data(vecs[i], pages[i])
        self.pages = pages

