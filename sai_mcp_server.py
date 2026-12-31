"""MCP server for PaintTool SAI v1 (.sai) — pure file-level, no SAI UI/process.

Transports:
  python3 sai_mcp_server.py                 -> stdio
  SAI_MCP_TRANSPORT=http python3 sai_mcp_server.py   -> streamable HTTP (host/port below)

Env: SAI_MCP_HOST (default 127.0.0.1), SAI_MCP_PORT (default 8765)
"""
import os
import struct
import tempfile
import time

from PIL import Image
from mcp.server.fastmcp import FastMCP as MCPServer

import sai_core as sc
import sai_layers as sl
import sai_draw as sd

server = MCPServer(
    "paint-tool-sai",
    instructions="Read, edit and write PaintTool SAI v1 .sai documents at the file level "
                 "(container cipher + VFS + raster layers). Raster layers only.",
)

_state = {"doc": None, "path": None}

# ---------------- helpers ----------------
def _doc():
    d = _state["doc"]
    if d is None:
        raise RuntimeError("no document open; call open_doc(path) first")
    return d

def _layer_node(doc, lid):
    n = doc.find('/layers/%08x' % int(lid))
    if n is None:
        raise ValueError("layer not found: %s" % lid)
    return n

def _get_layer(doc, lid):
    n = _layer_node(doc, lid)
    ln = sl.parse_layer(n.data)
    return n, ln

def _put_layer(node, ln):
    node.data = sl.build_layer(ln)

def _blend4(name):
    key = name.strip().lower()
    if key == 'passthrough':
        key = 'pass'
    if key not in sl.BLEND_TO_BYTES:
        raise ValueError("unknown blend mode: %s (use one of %s)" % (name, ", ".join(sl.BLEND_TO_BYTES)))
    return sl.BLEND_TO_BYTES[key]

def _blend_name(b4):
    return sl.BYTES_TO_BLEND.get(b4, b4.decode('latin1', 'replace'))

def _now_ts():
    return int((time.time() + 11644473600) * 10_000_000)

def _layers_info(doc):
    out = []
    for i, (ident, typ, unk) in enumerate(doc.laytbl()):
        n = doc.find('/layers/%08x' % ident)
        if n is None:
            out.append({"index": i, "id": ident, "type": typ, "missing": True})
            continue
        ln = sl.parse_layer(n.data)
        out.append({
            "index": i, "id": ident, "name": sl.layer_name(ln), "type": ln['type'],
            "opacity": ln['opacity'], "visible": bool(ln['visible']),
            "blend": _blend_name(ln['blend']), "bounds": [ln['x'], ln['y'], ln['w'], ln['h']],
            "raster": ln['type'] == 3,
        })
    return out

def _layer_image(doc, lid):
    n, ln = _get_layer(doc, lid)
    if ln['type'] != 3:
        raise ValueError("layer %s is type %d, only raster layers (type 3) carry pixel data" % (lid, ln['type']))
    return sl.decode_layer_image(ln), ln

def _composite(doc):
    W, H = doc.canvas_size()
    canvas = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    for ident, typ, _ in doc.laytbl():
        if typ != 3:
            continue
        try:
            im, ln = _layer_image(doc, ident)
        except ValueError:
            continue
        if not ln['visible']:
            continue
        sl.apply_opacity(im, max(0, min(100, ln['opacity'])))
        tmp = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        tmp.paste(im, (ln['x'], ln['y']))
        canvas = Image.alpha_composite(canvas, tmp)
    return canvas

# ---------------- tools ----------------
@server.tool()
def open_doc(path: str) -> dict:
    """Open a .sai (PaintTool SAI v1) document from disk and make it current."""
    doc = sc.SaiDoc.load(path)
    _state["doc"] = doc; _state["path"] = path
    W, H = doc.canvas_size()
    return {"path": path, "width": W, "height": H, "layers": len(doc.laytbl())}

@server.tool()
def list_layers() -> list:
    """List layers bottom-to-top with id, name, opacity, visibility, blend, bounds."""
    return _layers_info(_doc())

@server.tool()
def get_layer_png(layer_id: int, out_path: str = "") -> dict:
    """Decode one raster layer and save it as PNG."""
    doc = _doc()
    im, ln = _layer_image(doc, layer_id)
    out_path = out_path or os.path.join(tempfile.gettempdir(), 'sai_layer_%d.png' % layer_id)
    im.save(out_path)
    return {"path": out_path, "width": im.width, "height": im.height}

@server.tool()
def composite(out_path: str = "") -> dict:
    """Flatten visible raster layers (normal compositing) and save PNG."""
    doc = _doc()
    if not out_path:
        base = os.path.splitext(os.path.basename(_state["path"] or "doc"))[0]
        out_path = os.path.join(tempfile.gettempdir(), base + '.composite.png')
    im = _composite(doc)
    im.save(out_path)
    return {"path": out_path, "width": im.width, "height": im.height}

@server.tool()
def get_pixel(layer_id: int, x: int, y: int) -> list:
    """Return [r, g, b, a] at layer-local pixel (x, y)."""
    im, ln = _layer_image(_doc(), layer_id)
    if not (0 <= x < im.width and 0 <= y < im.height):
        raise ValueError("pixel out of layer bounds")
    return list(im.getpixel((x, y)))

@server.tool()
def thumbnail(out_path: str = "") -> dict:
    """Save the document thumbnail (stored as 32-bit BMP-like raw) as PNG."""
    doc = _doc()
    n = doc.find('/thumbnail')
    if n is None:
        raise ValueError("document has no /thumbnail")
    d = n.data
    if len(d) < 12:
        raise ValueError("thumbnail header truncated")
    w, h = struct.unpack_from('<II', d, 0)
    if w <= 0 or h <= 0 or len(d) < 12 + w * h * 4:
        raise ValueError("thumbnail data truncated or invalid (%dx%d, %d bytes)" % (w, h, len(d)))
    px = d[12:12 + w * h * 4]
    im = Image.frombuffer('RGBA', (w, h), bytes(px), 'raw', 'BGRA', 0, 1)
    out_path = out_path or os.path.join(tempfile.gettempdir(), 'sai_thumbnail.png')
    im.save(out_path)
    return {"path": out_path, "width": w, "height": h}

@server.tool()
def export_psd(out_path: str, include_layers: bool = True) -> dict:
    """Export the document as PSD (minimal valid writer); one PSD layer per raster layer."""
    doc = _doc()
    W, H = doc.canvas_size()
    metas = []
    if include_layers:
        for ident, typ, _ in doc.laytbl():
            if typ != 3:
                continue
            try:
                im, ln = _layer_image(doc, ident)
            except ValueError:
                continue
            metas.append({
                "name": sl.layer_name(ln),
                "image": im,
                "x": ln['x'],
                "y": ln['y'],
                "opacity": ln['opacity'],
                "visible": bool(ln['visible']),
                "blend": _blend_name(ln['blend']),
            })
    else:
        metas.append({"name": "Composite", "image": _composite(doc), "x": 0, "y": 0})
    sl.write_psd(out_path, doc, metas)
    return {"path": out_path, "width": W, "height": H, "layers": len(metas)}

@server.tool()
def set_opacity(layer_id: int, value: int) -> dict:
    """Set layer opacity, 0..100."""
    if not 0 <= value <= 100:
        raise ValueError("opacity must be 0..100")
    node, ln = _get_layer(_doc(), layer_id)
    ln['opacity'] = value
    _put_layer(node, ln)
    return {"id": layer_id, "opacity": value}

@server.tool()
def set_visible(layer_id: int, visible: bool) -> dict:
    """Show or hide a layer."""
    node, ln = _get_layer(_doc(), layer_id)
    ln['visible'] = 1 if visible else 0
    _put_layer(node, ln)
    return {"id": layer_id, "visible": visible}

@server.tool()
def set_blend_mode(layer_id: int, mode: str) -> dict:
    """Set blend mode: pass (alias: passthrough), normal, multiply, screen, overlay, luminosity, shade, lumishade, binary."""
    node, ln = _get_layer(_doc(), layer_id)
    ln['blend'] = _blend4(mode)
    _put_layer(node, ln)
    return {"id": layer_id, "blend": _blend_name(ln['blend'])}

@server.tool()
def rename_layer(layer_id: int, name: str) -> dict:
    """Rename a layer."""
    node, ln = _get_layer(_doc(), layer_id)
    sl.set_layer_name(ln, name)
    _put_layer(node, ln)
    return {"id": layer_id, "name": name}

@server.tool()
def reorder_layer(layer_id: int, index: int) -> dict:
    """Move a layer in the stacking order; index 0 = bottom, -1 = top."""
    doc = _doc()
    tbl = doc.laytbl()
    pos = next((i for i, e in enumerate(tbl) if e[0] == layer_id), None)
    if pos is None:
        raise ValueError("layer not in /laytbl: %s" % layer_id)
    item = tbl.pop(pos)
    if index < 0:
        index = len(tbl)
    index = max(0, min(index, len(tbl)))
    tbl.insert(index, item)
    doc.set_laytbl(tbl)
    return {"id": layer_id, "index": index, "order": [e[0] for e in tbl]}

@server.tool()
def replace_layer_pixels(layer_id: int, png_path: str) -> dict:
    """Replace a raster layer's pixels with a PNG (size must match layer bounds, multiples of 32)."""
    doc = _doc()
    node, ln = _get_layer(doc, layer_id)
    if ln['type'] != 3:
        raise ValueError("only raster layers supported")
    im = Image.open(png_path).convert('RGBA')
    if im.size != (ln['w'], ln['h']):
        raise ValueError("PNG is %dx%d, layer bounds are %dx%d" % (im.width, im.height, ln['w'], ln['h']))
    ln['payload'] = sl.encode_layer_payload(im, ln['w'], ln['h'])
    _put_layer(node, ln)
    return {"id": layer_id, "width": ln['w'], "height": ln['h']}

@server.tool()
def add_layer(name: str, png_path: str = "", index: int = -1, width: int = 0, height: int = 0) -> dict:
    """Add a new raster layer (bottom-to-top index; -1 = top).
    png_path: optional RGBA PNG matching the layer bounds. Without it, a transparent layer is created.
    width/height: layer bounds for a new transparent layer; default = existing layer bounds or canvas padded to 32."""
    doc = _doc()
    layers_node = doc.find('/layers')
    if layers_node is None:
        raise ValueError("document has no /layers folder")
    W, H = doc.canvas_size()
    if png_path:
        im = Image.open(png_path).convert('RGBA')
        w, h = im.size
    else:
        if width < 0 or height < 0 or bool(width) != bool(height):
            raise ValueError("width and height must both be positive (or both 0 for default)")
        if width and height:
            w, h = width, height
        else:
            w = h = 0
            for child in layers_node.children:
                try:
                    ex = sl.parse_layer(child.data)
                except ValueError:
                    continue
                if ex['type'] == 3 and ex['w'] > 0 and ex['h'] > 0 and ex['w'] % 32 == 0 and ex['h'] % 32 == 0:
                    w, h = ex['w'], ex['h']
                    break
            if not (w and h):
                w, h = ((W + 31) // 32) * 32, ((H + 31) // 32) * 32
        im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    if w % 32 or h % 32:
        raise ValueError("layer bounds must be multiples of 32 (got %dx%d)" % (w, h))
    ids = [e[0] for e in doc.laytbl()]
    for child in layers_node.children:
        try:
            ids.append(int(child.name, 16))
        except ValueError:
            pass
    new_id = (max(ids) + 1) if ids else 1
    payload = sl.encode_layer_payload(im, w, h)
    ts = _now_ts()
    ln = {
        'type': 3, 'id': new_id, 'x': 0, 'y': 0, 'w': w, 'h': h, 'unk18': 0,
        'opacity': 100, 'visible': 1, 'preserve': 0, 'clipping': 0, 'unk1c': 0,
        'blend': b'mron',
        'streams': [
            (b'grol', b'\0' * 8),
            (b'eman', sc.truncate_gbk(name, 255).ljust(256, b'\0')),
            (b'pxet', bytes([0x64, 0x00, 0x14])),
            (b'ffep', bytes([0x00, 0x64, 0x01])),
        ],
        'payload': payload,
    }
    node = sc.Node('%08x' % new_id, is_dir=False, data=sl.build_layer(ln), ts=ts)
    layers_node.children.append(node)
    tbl = doc.laytbl()
    i = len(tbl) if index < 0 else max(0, min(index, len(tbl)))
    tbl.insert(i, (new_id, 3, 46))
    doc.set_laytbl(tbl)
    return {"id": new_id, "index": i, "bounds": [w, h]}

def _draw_on_layer(layer_id, renderer, *args):
    node, ln = _get_layer(_doc(), layer_id)
    if ln['type'] != 3:
        raise ValueError("Drawing requires a raster layer")
    image = sl.decode_layer_image(ln)
    image, bounds = renderer(image, (ln['x'], ln['y']), *args)
    if bounds is not None:
        ln['payload'] = sl.encode_layer_payload(image, ln['w'], ln['h'])
        _put_layer(node, ln)
    return {"id": layer_id, "bounds": bounds}


@server.tool()
def paste_to_layer(layer_id: int, png_path: str, x: int = 0, y: int = 0, opacity: int = 100) -> dict:
    """Alpha-composite a PNG onto an existing raster layer in memory, without saving.
    Place its top-left at canvas (x,y), clip to layer bounds, and scale alpha by opacity (0..100).
    Returns id and affected [left,top,right,bottom) in canvas pixels, or null bounds for no coverage.
    """
    return _draw_on_layer(layer_id, sd.paste, png_path, x, y, opacity)


@server.tool()
def draw_line(layer_id: int, x0: float, y0: float, x1: float, y1: float,
              color: str = "#000000", width: float = 3) -> dict:
    """Draw a round-ended line in canvas pixels. Color: #RRGGBB or #RRGGBBAA."""
    return _draw_on_layer(layer_id, sd.brush, [[x0, y0], [x1, y1]], color, width)


@server.tool()
def draw_brush(layer_id: int, points: list[list[float]], color: str = "#000000",
               width: float = 8, pressures: list[float] | None = None) -> dict:
    """Draw a freehand stroke through [x,y] canvas points. Optional pressures are 0..1 per point."""
    return _draw_on_layer(layer_id, sd.brush, points, color, width, pressures)


@server.tool()
def draw_ellipse(layer_id: int, box: list[float], fill_color: str = "",
                 outline_color: str = "#000000", width: float = 3) -> dict:
    """Draw an ellipse inside canvas box [left,top,right,bottom]. Empty color disables fill/outline."""
    return _draw_on_layer(layer_id, sd.shape, box, "ellipse", fill_color, outline_color, width)


@server.tool()
def draw_rectangle(layer_id: int, box: list[float], fill_color: str = "",
                   outline_color: str = "#000000", width: float = 3) -> dict:
    """Draw a rectangle inside canvas box [left,top,right,bottom]."""
    return _draw_on_layer(layer_id, sd.shape, box, "rectangle", fill_color, outline_color, width)


@server.tool()
def draw_bezier(layer_id: int, points: list[list[float]], color: str = "#000000",
                width: float = 3) -> dict:
    """Draw a cubic Bezier through four [x,y] control points in canvas pixels."""
    return _draw_on_layer(layer_id, sd.bezier, points, color, width)


@server.tool()
def fill_region(layer_id: int, x: float, y: float, color: str, tolerance: int = 0) -> dict:
    """Flood-fill the selected raster layer from a canvas point; tolerance is 0..1020."""
    return _draw_on_layer(layer_id, sd.fill, x, y, color, tolerance)


@server.tool()
def draw_text(layer_id: int, x: float, y: float, text: str, size: int = 24,
              color: str = "#000000", font_path: str = "") -> dict:
    """Draw raster text at canvas top-left (x,y). Provide a font file for a specific typeface."""
    return _draw_on_layer(layer_id, sd.text, x, y, text, color, size, font_path)


@server.tool()
def merge_layers(layer_ids: list[int], name: str = "") -> dict:
    """Merge 2+ adjacent visible normal raster layers in document order, in memory only.
    Keeps the bottom ID, position and name unless renamed. Removes other selected layers.
    Bakes opacity, rejects clipping and padded unions over 32 million pixels. No undo.
    """
    doc = _doc()
    selected = set(layer_ids)
    if len(selected) < 2 or len(selected) != len(layer_ids):
        raise ValueError("provide at least two distinct layer IDs without duplicates")
    table = doc.laytbl()
    indices = [i for i, (lid, _, _) in enumerate(table) if lid in selected]
    if {table[i][0] for i in indices} != selected or len(indices) != len(selected):
        raise ValueError("missing or duplicate layer ID in /laytbl")
    first, last = indices[0], indices[-1]
    if last - first + 1 != len(indices):
        raise ValueError("layers must be adjacent in the document")
    if last + 1 < len(table) and _get_layer(doc, table[last + 1][0])[1]['clipping']:
        raise ValueError("the layer above clips to the selection")

    folder = doc.layers_dir()
    if folder is None:
        raise ValueError("document has no /layers folder")
    layers = []
    for lid, typ, _ in table[first:last + 1]:
        node, layer = _get_layer(doc, lid)
        if typ != 3 or layer['id'] != lid or sum(c.name == node.name for c in folder.children) != 1:
            raise ValueError("invalid or non-raster layer %d" % lid)
        layers.append(layer)

    merged = sl.merge_rasters(layers, name)
    data = sl.build_layer(merged)
    target = _layer_node(doc, merged['id'])
    removed = [layer['id'] for layer in layers[1:]]
    removed_names = {'%08x' % lid for lid in removed}
    children = [c for c in folder.children if c.name not in removed_names]
    # Complete all fallible decoding, encoding and validation before changing the document.
    doc.set_laytbl(table[:first + 1] + table[last + 1:])
    target.data = data
    folder.children = children
    return {"id": merged['id'], "index": first, "name": sl.layer_name(merged),
            "bounds": [merged[k] for k in ('x', 'y', 'w', 'h')], "removed": removed}


@server.tool()
def delete_layer(layer_id: int) -> dict:
    """Delete a raster layer from the document."""
    doc = _doc()
    tbl = doc.laytbl()
    if not any(e[0] == layer_id for e in tbl):
        raise ValueError("layer not in /laytbl: %s" % layer_id)
    doc.set_laytbl([e for e in tbl if e[0] != layer_id])
    layers_node = doc.find('/layers')
    if layers_node is not None:
        layers_node.children = [c for c in layers_node.children if c.name != '%08x' % layer_id]
    return {"deleted": layer_id, "remaining": [e[0] for e in doc.laytbl()]}

@server.tool()
def save(path: str = "") -> dict:
    """Save the current document to the given path (defaults to the opened file)."""
    doc = _doc()
    p = path or _state["path"]
    doc.save(p)
    if not _state["path"]:
        _state["path"] = p
    return {"path": p, "bytes": os.path.getsize(p)}

@server.tool()
def save_as(path: str) -> dict:
    """Save the current document to a new path (keeps the original file untouched)."""
    doc = _doc()
    doc.save(path)
    _state["path"] = path
    return {"path": path, "bytes": os.path.getsize(path)}

def main():
    transport = os.environ.get('SAI_MCP_TRANSPORT', 'stdio')
    if transport in ('http', 'streamable-http'):
        server.settings.host = os.environ.get('SAI_MCP_HOST', '127.0.0.1')
        server.settings.port = int(os.environ.get('SAI_MCP_PORT', '8765'))
        server.run(transport='streamable-http')
    else:
        server.run(transport='stdio')

if __name__ == '__main__':
    main()
