"""Keep catalogue artwork in formats every Roku can draw.

Roku's Poster node decodes baseline JPEG, PNG, GIF and BMP. Images from the web are often
progressive JPEGs, WebP, JPEG XL, HEIC or AVIF, sometimes with a ".jpg" name, and those show
up as a blank space on the TV. This module detects the real format from the file contents and
re-encodes anything else with tools/build/roku_image (macOS image decoders, built from
tools/roku_image.swift with swiftc the first time it is needed).
"""
import json
import os
import shutil
import subprocess
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOL_SRC = os.path.join(ROOT, "tools", "roku_image.swift")
TOOL = os.path.join(ROOT, "tools", "build", "roku_image")
SAFE = {"jpeg", "png", "gif", "bmp"}
_build_lock = threading.Lock()


def sniff(path):
    """Real image format from the first bytes: jpeg / jpeg-progressive / png / gif / bmp / webp /
    jxl / heic / avif / tiff / unknown."""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
    except OSError:
        return "unknown"
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg-progressive" if _progressive(path) else "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:2] == b"BM":
        return "bmp"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:2] == b"\xff\x0a" or head[:12] == b"\x00\x00\x00\x0cJXL \r\n\x87\n":
        return "jxl"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"):
            return "heic"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    return "unknown"


def _progressive(path):
    """Walk the JPEG markers up to the first frame header: SOF2/SOF6/SOF10/SOF14 = progressive."""
    with open(path, "rb") as f:
        data = f.read(512 * 1024)
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
            i += 1 if marker == 0xFF else 2
            continue
        if marker in (0xC2, 0xC6, 0xCA, 0xCE):
            return True
        if marker in (0xC0, 0xC1, 0xC3, 0xC5, 0xC7, 0xC9, 0xCB, 0xCD, 0xCF):
            return False
        if marker == 0xDA:            # start of scan before any frame header: treat as baseline
            return False
        seg = int.from_bytes(data[i + 2:i + 4], "big")
        i += 2 + seg
    return False


def roku_safe(path):
    return sniff(path) in SAFE


def _tool():
    """Path to the converter, building it with swiftc if needed (None if that isn't possible)."""
    with _build_lock:
        if os.path.exists(TOOL) and os.path.getmtime(TOOL) >= os.path.getmtime(TOOL_SRC):
            return TOOL
        if not shutil.which("swiftc"):
            return TOOL if os.path.exists(TOOL) else None
        os.makedirs(os.path.dirname(TOOL), exist_ok=True)
        r = subprocess.run(["swiftc", "-O", TOOL_SRC, "-o", TOOL], capture_output=True, text=True, timeout=300)
        return TOOL if r.returncode == 0 else None


def make_roku_safe(path, keep_name=False):
    """Convert `path` in place if Roku can't draw it.

    keep_name=False (uploads): the extension follows the new format (photo.webp -> photo.jpg).
    keep_name=True (existing files referenced by the catalogue): the file name stays; a .png name
    gets PNG data, anything else JPEG.
    Returns {"changed", "from", "to", "path", "note"} or {"changed": False, ...}.
    """
    fmt = sniff(path)
    if fmt in SAFE:
        return {"changed": False, "from": fmt, "path": path}
    tool = _tool()
    if not tool:
        return {"changed": False, "from": fmt, "path": path,
                "warning": f"{os.path.basename(path)} is {fmt}, which Roku can't display, and the converter "
                           "isn't available (needs macOS with swiftc)."}
    base, ext = os.path.splitext(path)
    if keep_name:
        want = "png" if ext.lower() == ".png" else "jpeg"
    else:
        want = "auto"
    tmp = base + ".roku-tmp"
    r = subprocess.run([tool, path, tmp, want], capture_output=True, text=True, timeout=120)
    try:
        info = json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        info = {"ok": False, "error": (r.stderr or "converter failed").strip()[:200]}
    if not info.get("ok"):
        if os.path.exists(tmp):
            os.remove(tmp)
        return {"changed": False, "from": fmt, "path": path,
                "warning": f"{os.path.basename(path)} is {fmt} and could not be converted: {info.get('error')}"}
    if keep_name:
        out = path
    else:
        out = base + (".png" if info["format"] == "png" else ".jpg")
        if out != path and os.path.exists(out):       # never overwrite another file
            k = 2
            while os.path.exists(f"{base}-{k}{os.path.splitext(out)[1]}"):
                k += 1
            out = f"{base}-{k}{os.path.splitext(out)[1]}"
    os.replace(tmp, out)
    if out != path and os.path.exists(path):
        os.remove(path)
    label = {"jpeg-progressive": "progressive JPEG"}.get(fmt, fmt.upper())
    note = f"Converted {label} to {'PNG' if info['format'] == 'png' else 'baseline JPEG'} so Roku can display it"
    if info.get("scaled"):
        note += f" (scaled to {info['width']}x{info['height']})"
    return {"changed": True, "from": fmt, "to": info["format"], "path": out, "note": note + "."}


def sweep(folder):
    """Fix every existing image in `folder` in place (names kept, so catalogue paths stay valid)."""
    fixed = []
    if not os.path.isdir(folder):
        return fixed
    for name in sorted(os.listdir(folder)):
        p = os.path.join(folder, name)
        if not os.path.isfile(p) or name.startswith("."):
            continue
        if os.path.splitext(name)[1].lower() not in (".jpg", ".jpeg", ".png", ".webp", ".jxl", ".heic", ".avif", ".tif", ".tiff"):
            continue
        if sniff(p) in SAFE:
            continue
        r = make_roku_safe(p, keep_name=True)
        if r.get("changed"):
            fixed.append(f"{name}: {r['from']} -> {r['to']}")
            print(f"  [images] {name}: {r['note']}", flush=True)
        elif r.get("warning"):
            print(f"  [images] {r['warning']}", flush=True)
    return fixed
