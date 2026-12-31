# SAI1 MCP

简体中文 | [English](README.en.md)

通过 MCP 协议读取、编辑和绘制 PaintTool SAI v1（`.sai`）文件。服务直接操作文件，无需启动或控制 PaintTool SAI 窗口。不支持 SAI2（`.sai2`）。

## 功能

- **文档与导出**：打开 `.sai` 文档、读取缩略图和像素、生成合成预览 PNG、导出最简 PSD。
- **图层管理**支持列出、添加、合并、删除、重命名和重排图层，也可设置不透明度、可见性和混合模式。
- **像素与绘画**支持在已有图层上叠加 PNG、整层替换、绘制直线、笔刷笔触、三次贝塞尔曲线、椭圆、矩形和栅格文字，或填充连通区域。

## 安装

需要 Python 3.10+。依赖见 [requirements.txt](requirements.txt)（`mcp>=1.30,<2`、`pillow`；`draw_text` 回退到默认字体时需要 Pillow 10+）。

```bash
git clone https://github.com/LiuXing0327/SAI-MCP.git
cd SAI-MCP
pip install -r requirements.txt
```

如需隔离依赖（或在 Linux/macOS 上避免系统 Python 限制），可选使用虚拟环境：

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

## 运行与接入

服务默认使用 `stdio` 传输。可在任意支持 `stdio` 的 MCP 客户端中配置（将路径替换为实际位置；若使用虚拟环境，将 `command` 改为该环境的 Python 解释器路径）：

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

Windows 下将 `args` 设为 `["C:\\path\\to\\SAI-MCP\\sai_mcp_server.py"]`（若使用 `.venv`，`command` 可设为 `C:\\path\\to\\SAI-MCP\\.venv\\Scripts\\python.exe`）。

### Streamable HTTP（可选）

设置 `SAI_MCP_TRANSPORT=http`（或 `streamable-http`）即可启用本机 HTTP 服务，默认监听 `127.0.0.1:8765`（可通过 `SAI_MCP_HOST`、`SAI_MCP_PORT` 覆盖），端点为 `/mcp`：

```bash
SAI_MCP_TRANSPORT=http SAI_MCP_PORT=8765 python sai_mcp_server.py
```

```powershell
$env:SAI_MCP_TRANSPORT = 'http'
$env:SAI_MCP_PORT = '8765'
python sai_mcp_server.py
```

> HTTP 模式不包含认证，且共享单个当前文档状态，仅建议用于本机单客户端环境。

## 快速示例

服务在内存中维护单个当前文档，典型流程：`open_doc` → 编辑 / 绘画 → `save_as`。

1. 调用 `open_doc` 打开画作副本，再用 `list_layers` 查看图层。
2. 调用 `add_layer` 新建栅格层，记录返回的 `id`。
3. 调用 `draw_brush` 绘制笔触（将 `20` 替换为实际图层 ID）：

```json
{
  "layer_id": 20,
  "points": [[100, 100], [120, 110], [140, 120], [160, 130]],
  "width": 10,
  "pressures": [0.1, 0.8, 1.0, 0.1],
  "color": "#536B45"
}
```

4. 调用 `save_as` 保存到新文件。

**约定：**
- `paste_to_layer`、`draw_*` 与 `fill_region` 使用**画布像素**坐标。`get_pixel` 使用**图层局部**坐标。
- 颜色支持名称（如 `red`）、`#RRGGBB` 或 `#RRGGBBAA`。
- `pressures` 长度须与 `points` 一致，取值 `0`–`1`，控制各点笔触宽度。

### 在已有层上续画

例如把 Python 生成的透明 PNG 叠加到「基本色」层，再向「细节」层补一笔。用 `list_layers` 返回的实际 ID 替换示例值。

```json
{"layer_id": 20, "png_path": "sofa.png", "x": 320, "y": 600}
```

```json
{"layer_id": 21, "png_path": "folds.png", "x": 325, "y": 608, "opacity": 80}
```

两次均调用 `paste_to_layer`。若「细节」分散在相邻临时层 21、22，可调用 `merge_layers` 并传入 `{"layer_ids":[21,22],"name":"细节"}`。这两个工具只修改内存，出错时保留原状态。重复叠加会累积颜色，合并会移除源层且没有撤销，建议先预览再 `save_as`。

## 工具一览（26 个）

### 文档与导出

| 工具 | 参数与说明 |
| --- | --- |
| `open_doc` | `(path)` 打开 `.sai` 文档，返回路径、宽高和图层数 |
| `list_layers` | `()` 自底向上返回图层列表（`index`、`id`、`name`、`type`、`opacity`、`visible`、`blend`、`bounds`、`raster`） |
| `get_layer_png` | `(layer_id, out_path="")` 导出单个栅格图层为 PNG（默认写入系统临时目录） |
| `composite` | `(out_path="")` 按普通混合拍平可见栅格层为 PNG（默认写入系统临时目录） |
| `get_pixel` | `(layer_id, x, y)` 读取图层局部坐标 `(x, y)` 的 `[r, g, b, a]` |
| `thumbnail` | `(out_path="")` 导出内嵌缩略图为 PNG（默认写入系统临时目录） |
| `export_psd` | `(out_path, include_layers=True)` 导出最简 PSD；`include_layers=False` 时导出单层合成结果 |

### 图层管理

| 工具 | 参数与说明 |
| --- | --- |
| `set_opacity` | `(layer_id, value)` 设置不透明度（`0`–`100`） |
| `set_visible` | `(layer_id, visible)` 显示或隐藏图层 |
| `set_blend_mode` | `(layer_id, mode)` 设置混合模式：`pass`（别名 `passthrough`）、`normal`、`multiply`、`screen`、`overlay`、`luminosity`、`shade`、`lumishade`、`binary` |
| `rename_layer` | `(layer_id, name)` 重命名图层（GBK 编码） |
| `reorder_layer` | `(layer_id, index)` 调整堆叠顺序（`0` 最底层，`-1` 最顶层） |
| `add_layer` | `(name, png_path="", index=-1, width=0, height=0)` 新增栅格层（宽高须为 32 的倍数） |
| `merge_layers` | `(layer_ids, name="")` 按文档层序合并至少两个相邻、可见、普通混合的栅格层。ID 不可重复。保留最下层的 ID、位置和默认名称，将不透明度烘入像素并设为 100%。返回 `id`、`index`、`name`、`bounds=[x,y,w,h]` 和移除的 ID 列表 `removed` |
| `delete_layer` | `(layer_id)` 从 `/laytbl` 和 `/layers` 中删除图层 |

### 像素与绘画

| 工具 | 参数与说明 |
| --- | --- |
| `replace_layer_pixels` | `(layer_id, png_path)` 用尺寸匹配图层边界的 RGBA PNG 替换像素（宽高须为 32 的倍数） |
| `paste_to_layer` | `(layer_id, png_path, x=0, y=0, opacity=100)` 按普通 Alpha 合成叠加任意尺寸 PNG，左上角定位到画布坐标，按图层边界裁剪。叠加不透明度为 0–100。返回 `id` 和覆盖范围 `bounds=[left,top,right,bottom]`（不含右、下边界），无覆盖时为 `null`，跳过写入 |
| `draw_line` | `(layer_id, x0, y0, x1, y1, color="#000000", width=3)` 绘制圆头直线 |
| `draw_brush` | `(layer_id, points, color="#000000", width=8, pressures=None)` 绘制自由笔触，支持逐点笔压（`0`–`1`） |
| `draw_ellipse` | `(layer_id, box, fill_color="", outline_color="#000000", width=3)` 在 `[left, top, right, bottom]` 内绘制椭圆；空颜色表示禁用填充或描边 |
| `draw_rectangle` | `(layer_id, box, fill_color="", outline_color="#000000", width=3)` 在 `[left, top, right, bottom]` 内绘制矩形；空颜色表示禁用填充或描边 |
| `draw_bezier` | `(layer_id, points, color="#000000", width=3)` 用四个 `[x, y]` 控制点绘制三次贝塞尔曲线 |
| `fill_region` | `(layer_id, x, y, color, tolerance=0)` 填充目标图层上的连通区域（`tolerance` 为 `0`–`1020` 的 RGBA 曼哈顿距离） |
| `draw_text` | `(layer_id, x, y, text, size=24, color="#000000", font_path="")` 在左上角 `(x, y)` 绘制栅格文字（长度 `1`–`2000`，字号 `1`–`512`） |

### 保存

| 工具 | 参数与说明 |
| --- | --- |
| `save` | `(path="")` 保存到指定路径；省略 `path` 时**覆盖当前打开的文件** |
| `save_as` | `(path)` 另存为新路径并更新当前文档路径 |

## 校验

建议始终在副本上操作并使用 `save_as` 输出新文件。可用 `sai_verify.py` 校验 `.sai` 容器的内部结构（校验和、块链、FAT 遍历和超级块页数）：

```bash
python sai_verify.py edited.sai
```

可同时传入多个文件，脚本会**分别独立校验每个文件**，不会对比文件内容差异。结构校验不能代替在 PaintTool SAI 中实际打开检查。

## 限制

- 仅支持栅格层（`type == 3`）的解码与像素编辑；文件夹、蒙版和矢量线稿层不支持。
- 每个活动 32×32 瓦片含 4 条未公开用途的附加 RLE 流。仅改元数据时保留原像素负载。像素编辑（包括叠加与合并）会重编码结果层并清零这 4 条流，半透明颜色可能有舍入误差。
- `paste_to_layer` 直接编辑像素，不执行保护不透明度。`merge_layers` 拒绝选中剪贴层或上方紧邻剪贴层的情况。合并范围取各层边界的并集，保留画布外像素，宽高向上补齐到 32 的倍数，补齐后最多 3200 万像素。
- 新建图层和替换像素时，宽高须为 32 的倍数。
- `composite` 仅按普通混合拍平可见栅格层，忽略混合模式、剪贴蒙版、保护不透明度及文件夹层级/可见性。
- `export_psd` 仅导出栅格层；支持不透明度、可见性、常见混合模式（`normal`、`multiply`、`screen`、`overlay`、`pass`）以及 Unicode 图层名（`luni`），其他混合模式回退为 `normal`，兼容用传统名称字段仍按 `latin1` 写入。
- 文件内部目录名与图层名使用 `GBK` 编码，超出 GBK 的字符会被替换。
- `fill_region` 仅读取目标图层，修改后返回整个图层边界；`draw_text` 未指定 `font_path` 时依次尝试 `%WINDIR%\Fonts\msyh.ttc`、`DejaVuSans.ttf` 和 Pillow 默认字体。
- 无撤销/重做，也不会刷新已打开的 SAI 窗口。

## 项目结构

| 文件 | 说明 |
| --- | --- |
| [sai_mcp_server.py](sai_mcp_server.py) | MCP 服务入口与工具注册 |
| [sai_core.py](sai_core.py) | SAI v1 容器加解密与 VFS 读写 |
| [sai_layers.py](sai_layers.py) | 图层解析、32×32 瓦片 RLE 编解码与 PSD 导出 |
| [sai_draw.py](sai_draw.py) | 栅格绘图与超采样渲染 |
| [sai_verify.py](sai_verify.py) | 文件容器结构校验脚本 |
| [requirements.txt](requirements.txt) | Python 依赖清单 |

## 许可与致谢

本项目代码使用 [MIT 许可证](LICENSE)。容器解密所用的 `UserKey` 表取自 [Wunkolo/libsai](https://github.com/Wunkolo/libsai)，相关算法示例改编自其 README；上游版权声明和完整许可证见 [LICENSES/libsai-MIT.txt](LICENSES/libsai-MIT.txt)。
