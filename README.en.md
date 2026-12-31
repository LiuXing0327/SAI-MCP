# SAI1 MCP

[简体中文](README.md) | English

Read, edit, and draw in PaintTool SAI v1 (`.sai`) files over MCP. The server operates directly on files and does not require or control a running PaintTool SAI window. SAI2 (`.sai2`) is not supported.

## Features

- **Document & export:** open `.sai` documents, read embedded thumbnails and pixels, render composite PNG previews, and export minimal PSD files.
- **Layer management** supports listing, adding, merging, deleting, renaming, and reordering layers, plus opacity, visibility, and blend controls.
- **Pixels & drawing** supports PNG overlays, full raster replacement, lines, brush strokes, cubic Bézier curves, ellipses, rectangles, raster text, and flood fills.

## Installation

Requires Python 3.10+. Dependencies are listed in [requirements.txt](requirements.txt) (`mcp>=1.30,<2`, `pillow`; Pillow 10+ is required if `draw_text` falls back to the default font).

```bash
git clone https://github.com/LiuXing0327/SAI-MCP.git
cd SAI-MCP
pip install -r requirements.txt
```

Optionally, use a virtual environment to isolate dependencies (or avoid system-Python restrictions on Linux/macOS):

```bash
# macOS / Linux
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

```powershell
# Windows (PowerShell)
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Usage

The server uses `stdio` transport by default. Configure it in any MCP client that supports `stdio` (replace the path with your local checkout; if using a virtual environment, point `command` to that environment's Python executable):

```json
{
  "mcpServers": {
    "paint-tool-sai": {
      "command": "python",
      "args": ["/path/to/SAI-MCP/sai_mcp_server.py"]
    }
  }
}
```

On Windows, set `args` to `["C:\\path\\to\\SAI-MCP\\sai_mcp_server.py"]` (and if using `.venv`, set `command` to `C:\\path\\to\\SAI-MCP\\.venv\\Scripts\\python.exe`).

### Streamable HTTP (Optional)

Set `SAI_MCP_TRANSPORT=http` (or `streamable-http`) to run over local HTTP. Defaults to `127.0.0.1:8765` (override via `SAI_MCP_HOST` and `SAI_MCP_PORT`) at endpoint `/mcp`:

```bash
SAI_MCP_TRANSPORT=http SAI_MCP_PORT=8765 python sai_mcp_server.py
```

```powershell
$env:SAI_MCP_TRANSPORT = 'http'
$env:SAI_MCP_PORT = '8765'
python sai_mcp_server.py
```

> HTTP mode has no authentication and shares a single global document state. Use it only for local single-client setups.

## Quick Example

The server keeps one active document in memory: `open_doc` → edit / draw → `save_as`.

1. Call `open_doc` on a copy of your artwork, then `list_layers` to inspect layers.
2. Call `add_layer` to create a raster layer and note the returned `id`.
3. Call `draw_brush` (replace `20` with the actual layer ID):

```json
{
  "layer_id": 20,
  "points": [[100, 100], [120, 110], [140, 120], [160, 130]],
  "width": 10,
  "pressures": [0.1, 0.8, 1.0, 0.1],
  "color": "#536B45"
}
```

4. Call `save_as` to write to a new file.

**Conventions:**
- `paste_to_layer`, `draw_*` and `fill_region` use **canvas pixel** coordinates. `get_pixel` uses **layer-local** coordinates.
- Colors accept CSS/Pillow names (e.g. `red`), `#RRGGBB`, or `#RRGGBBAA`.
- `pressures` must match the length of `points`, with values in `0`–`1` controlling width per point.

### Painting on existing layers

Call `paste_to_layer` twice to place a transparent PNG on a base color layer and add strokes to a detail layer. Substitute the actual IDs from `list_layers`.

```json
{"layer_id": 20, "png_path": "sofa.png", "x": 320, "y": 600}
```

```json
{"layer_id": 21, "png_path": "folds.png", "x": 325, "y": 608, "opacity": 80}
```

If detail work spans adjacent temporary layers 21 and 22, call `merge_layers` with `{"layer_ids":[21,22],"name":"Details"}`. Both tools edit memory only and leave the document unchanged on failure. Repeated pastes accumulate color. Merging removes source layers without undo. Preview before calling `save_as`.

## Tools (26)

### Document & Export

| Tool | Parameters & Description |
| --- | --- |
| `open_doc` | `(path)` Open a `.sai` document; returns path, width, height, and layer count |
| `list_layers` | `()` List layers bottom-to-top (`index`, `id`, `name`, `type`, `opacity`, `visible`, `blend`, `bounds`, `raster`) |
| `get_layer_png` | `(layer_id, out_path="")` Export a raster layer as PNG (defaults to temp dir) |
| `composite` | `(out_path="")` Flatten visible raster layers using normal blending as PNG (defaults to temp dir) |
| `get_pixel` | `(layer_id, x, y)` Return `[r, g, b, a]` at layer-local coordinates `(x, y)` |
| `thumbnail` | `(out_path="")` Export the embedded thumbnail as PNG (defaults to temp dir) |
| `export_psd` | `(out_path, include_layers=True)` Export a minimal PSD; `include_layers=False` writes a single composite layer |

### Layer Management

| Tool | Parameters & Description |
| --- | --- |
| `set_opacity` | `(layer_id, value)` Set opacity (`0`–`100`) |
| `set_visible` | `(layer_id, visible)` Show or hide a layer |
| `set_blend_mode` | `(layer_id, mode)` Set blend mode: `pass` (alias: `passthrough`), `normal`, `multiply`, `screen`, `overlay`, `luminosity`, `shade`, `lumishade`, `binary` |
| `rename_layer` | `(layer_id, name)` Rename a layer (GBK encoded) |
| `reorder_layer` | `(layer_id, index)` Move a layer in the stacking order (`0` bottom, `-1` top) |
| `add_layer` | `(name, png_path="", index=-1, width=0, height=0)` Add a raster layer (width and height must be multiples of 32) |
| `merge_layers` | `(layer_ids, name="")` Merge two or more adjacent visible normal raster layers in document order. IDs must be distinct. Keeps the bottom ID, position and default name. Bakes opacity into pixels and sets opacity to 100%. Returns `id`, `index`, `name`, `bounds=[x,y,w,h]` and `removed` IDs |
| `delete_layer` | `(layer_id)` Delete a layer from `/laytbl` and `/layers` |

### Pixels & Drawing

| Tool | Parameters & Description |
| --- | --- |
| `replace_layer_pixels` | `(layer_id, png_path)` Replace a raster layer's pixels with an RGBA PNG matching its bounds (multiples of 32) |
| `paste_to_layer` | `(layer_id, png_path, x=0, y=0, opacity=100)` Alpha-composite any PNG size at canvas top-left (x,y), clipped to the layer. Overlay opacity is 0–100%. Returns `id` and coverage `bounds=[left,top,right,bottom]` (exclusive right and bottom). No coverage returns `null` bounds and skips writing |
| `draw_line` | `(layer_id, x0, y0, x1, y1, color="#000000", width=3)` Draw a round-ended line |
| `draw_brush` | `(layer_id, points, color="#000000", width=8, pressures=None)` Draw a stroke with optional per-point pressure (`0`–`1`) |
| `draw_ellipse` | `(layer_id, box, fill_color="", outline_color="#000000", width=3)` Draw an ellipse inside `[left, top, right, bottom]`; empty color disables fill or outline |
| `draw_rectangle` | `(layer_id, box, fill_color="", outline_color="#000000", width=3)` Draw a rectangle inside `[left, top, right, bottom]`; empty color disables fill or outline |
| `draw_bezier` | `(layer_id, points, color="#000000", width=3)` Draw a cubic Bézier curve from four `[x, y]` control points |
| `fill_region` | `(layer_id, x, y, color, tolerance=0)` Flood-fill a connected region on the target layer (`tolerance`: `0`–`1020`, RGBA Manhattan distance) |
| `draw_text` | `(layer_id, x, y, text, size=24, color="#000000", font_path="")` Draw raster text at top-left `(x, y)` (length `1`–`2000`, size `1`–`512`) |

### Saving

| Tool | Parameters & Description |
| --- | --- |
| `save` | `(path="")` Save to `path`; omitting `path` **overwrites the currently opened file** |
| `save_as` | `(path)` Save to a new path and update the active document path |

## Verification

Work on a copy and prefer `save_as` to write to a new file. You can verify container structure (page checksums, block chains, FAT walk, and superblock page count) with `sai_verify.py`:

```bash
python sai_verify.py edited.sai
```

Passing multiple files validates **each file independently** — it does not diff their contents. Structural validation does not replace opening the output in PaintTool SAI.

## Limitations

- Only raster layers (`type == 3`) support decoding and pixel editing; folders, masks, and linework layers do not.
- Each active 32×32 tile has 4 undocumented extra RLE streams. Metadata-only edits preserve the raw payload. Pixel edits, including pastes and merges, re-encode the output layer and zero those streams. Translucent colors may round slightly.
- `paste_to_layer` edits pixels directly and ignores preserve alpha. `merge_layers` rejects clipped layers and selections with a clipped layer immediately above them. It keeps off-canvas pixels and pads the union of layer bounds to multiples of 32, with a maximum of 32 million pixels after padding.
- New layers and pixel replacements require width and height to be multiples of 32.
- `composite` flattens visible raster layers using normal blending only, ignoring blend modes, clipping, preserve alpha, and folder hierarchy/visibility.
- `export_psd` exports raster layers only, preserving opacity, visibility, standard blend modes (`normal`, `multiply`, `screen`, `overlay`, `pass`; others fall back to `normal`), and Unicode layer names (`luni`), while the legacy name field remains `latin1`.
- VFS and layer names inside `.sai` files use `GBK` encoding; characters outside GBK are replaced.
- `fill_region` reads only the target layer and returns the full layer bounds when modified. Without `font_path`, `draw_text` tries `%WINDIR%\Fonts\msyh.ttc`, `DejaVuSans.ttf`, and Pillow's default font.
- No undo/redo or live sync with an open SAI window.

## Project Structure

| File | Description |
| --- | --- |
| [sai_mcp_server.py](sai_mcp_server.py) | MCP server entry point and tool definitions |
| [sai_core.py](sai_core.py) | SAI v1 container cipher and VFS I/O |
| [sai_layers.py](sai_layers.py) | Layer parser, 32×32 tile RLE codec, and PSD export |
| [sai_draw.py](sai_draw.py) | Raster drawing and supersampled rendering |
| [sai_verify.py](sai_verify.py) | Container structure verifier |
| [requirements.txt](requirements.txt) | Python dependencies |

## License & Attribution

This project's code is under the [MIT License](LICENSE). The `UserKey` table and adapted README algorithm examples are from [Wunkolo/libsai](https://github.com/Wunkolo/libsai); see [LICENSES/libsai-MIT.txt](LICENSES/libsai-MIT.txt) for the upstream copyright notice and full MIT license.
