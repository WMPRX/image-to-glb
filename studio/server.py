"""Image-to-GLB Studio: dependency-free web server (Python stdlib + numpy + Pillow).

    python studio/server.py            # http://127.0.0.1:8765
    python studio/server.py --port 9000 --host 0.0.0.0
"""

import argparse
import base64
import io
import json
import mimetypes
import os
import re
import sys
import threading
import time
import uuid
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PIL import Image  # noqa: E402

import generators  # noqa: E402
from glb_toolkit import (  # noqa: E402
    export_glb_bytes,
    package_asset_zip,
    render_preview_sheet,
    validate_glb_bytes,
    verify_and_fix_winding,
)

STATIC = os.path.join(HERE, "static")
OUT = os.path.join(os.path.dirname(HERE), "output", "studio")
MAX_BODY = 25 * 1024 * 1024
ID_RE = re.compile(r"^[a-f0-9]{12}$")
LOCK = threading.Lock()  # numpy rasterizer is CPU heavy; keep jobs serial


_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def slug(s, default="asset"):
    s = (s or "").translate(_TR)
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (s or "").strip()).strip("_").lower()
    return (s or default)[:40]


def run_job(req: dict) -> dict:
    mode = req.get("mode", "auto")
    params = req.get("params") or {}
    prompt = req.get("prompt", "")
    name = slug(req.get("name") or prompt or mode)
    image = None
    if req.get("image"):
        data = req["image"].split(",", 1)[-1]
        image = Image.open(io.BytesIO(base64.b64decode(data)))
        image.load()
    with LOCK:
        t0 = time.time()
        nodes, textures, mats, notes = generators.generate(mode, params, image, prompt)
        total, fixed = verify_and_fix_winding(nodes)
        glb, stats = export_glb_bytes(nodes, textures, mats, root_name=name.title().replace("_", "") + "_Root")
        validate_glb_bytes(glb)
        jid = uuid.uuid4().hex[:12]
        d = os.path.join(OUT, jid)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name + ".glb"), "wb") as f:
            f.write(glb)
        package_asset_zip(os.path.join(d, name + "_asset.zip"), name + ".glb", glb, stats, notes)
        want_preview = bool(req.get("preview", True))
        if want_preview:
            render_preview_sheet(glb, os.path.join(d, name + "_preview.png"), title=f"{name}.glb | 4-Angle Preview",
                                 panel_w=560, panel_h=380)
        stats["fixed_faces"] = fixed
        stats["seconds"] = round(time.time() - t0, 2)
    base = f"/files/{jid}/"
    return {
        "id": jid, "name": name, "stats": stats, "notes": notes,
        "glb": base + name + ".glb", "zip": base + name + "_asset.zip",
        "preview": base + name + "_preview.png" if want_preview else None,
        "mode": mode,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "GLBStudio/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[studio] " + fmt % args + "\n")

    def _send(self, code, body: bytes, ctype="application/octet-stream", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _file(self, path, download=False):
        if not os.path.isfile(path):
            return self._json(404, {"error": "not found"})
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.endswith(".glb"):
            ctype = "model/gltf-binary"
        if path.endswith(".js") or path.endswith(".mjs"):
            ctype = "text/javascript"
        extra = {"Content-Disposition": f'attachment; filename="{os.path.basename(path)}"'} if download else None
        with open(path, "rb") as f:
            self._send(200, f.read(), ctype, extra)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/presets":
            return self._json(200, {k: {"label": v["label"], "params": v["params"]} for k, v in generators.PRESETS.items()})
        if path.startswith("/files/"):
            parts = path.split("/")
            if len(parts) == 4 and ID_RE.match(parts[2]) and os.path.basename(parts[3]) == parts[3]:
                return self._file(os.path.join(OUT, parts[2], parts[3]), download=parts[3].endswith(".zip"))
            return self._json(404, {"error": "not found"})
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.normpath(os.path.join(STATIC, rel))
        if not full.startswith(STATIC + os.sep):
            return self._json(403, {"error": "forbidden"})
        self._file(full)

    def do_POST(self):
        if urlparse(self.path).path != "/api/generate":
            return self._json(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > MAX_BODY:
                return self._json(413, {"error": "Geçersiz veya çok büyük istek (maks 25 MB)."})
            req = json.loads(self.rfile.read(n))
            self._json(200, run_job(req))
        except ValueError as e:
            self._json(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json(500, {"error": f"Üretim hatası: {e}"})


def main():
    ap = argparse.ArgumentParser(description="Image-to-GLB Studio")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"GLB Studio -> http://{a.host}:{a.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
