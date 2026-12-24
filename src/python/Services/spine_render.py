"""Spine 3.8 皮肤渲染器:把 .skel/.atlas/.png 渲染成桌宠透明序列帧。

背景:游戏 skel 是标准 Spine 3.8.99 二进制(spine-c 4.2 的 spinepy 读不了),
用官方 spine-webgl 3.8 JS 运行时 + QtWebEngine 离屏画布逐帧步进读出 RGBA。
QWebEngine 只能活在主线程,所以游戏导入流程由 run.py --render-child 子进程调用本模块。

对外接口:
    render_skin(prefix, idle_out, walk_out, ...) -> dict 摘要
    main() 命令行用法见 scripts/spine_render.py
"""
import argparse
import base64
import http.server
import io
import json
import os
import socketserver
import sys
import threading
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]

PAGE = Path(__file__).with_name("assets") / "page.html"

# 单位动画命名映射(游戏内惯例优先)
IDLE_ANIMS = ("Relax", "idle", "Idle", "Default")
WALK_ANIMS = ("Move", "walk", "Walk", "Run")


def _serve(work_dir: str):
    class Q(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=work_dir, **kw)

        def log_message(self, *a):
            pass

    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Q)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


class Bridge:
    """QWebEngineView 交互辅助:同步执行 JS 并等回调。"""

    def __init__(self, view: QWebEngineView):
        self.view = view

    def run_js(self, js, timeout_ms=60000):
        loop = QEventLoop()
        box = {}

        def cb(v):
            box["v"] = v
            loop.quit()

        self.view.page().runJavaScript(js, cb)
        QTimer.singleShot(timeout_ms, loop.quit)
        loop.exec()
        return box.get("v", "TIMEOUT")

    def wait(self, js_cond, timeout_ms=30000, interval=150):
        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(interval)
        state = {"ok": False}

        def poll():
            v = self.run_js(js_cond, timeout_ms=10000)
            if v:
                state["ok"] = True
                loop.quit()

        timer.timeout.connect(poll)
        QTimer.singleShot(timeout_ms, loop.quit)
        timer.start()
        loop.exec()
        timer.stop()
        return state["ok"]


def _prepare_work(prefix: Path, work: Path):
    work.mkdir(parents=True, exist_ok=True)
    # ark skel 即标准 Spine 3.8.99 二进制(开头 1C+28 是官方 hash 字段,勿剥离)
    (work / "skeleton.bin").write_bytes(prefix.with_suffix(".skel").read_bytes())
    atlas_text = prefix.with_suffix(".atlas").read_text(encoding="utf-8").lstrip()
    lines = atlas_text.splitlines()
    for i, ln in enumerate(lines):
        if ln.strip().lower().endswith((".png", ".jpg", ".jpeg")):
            src = prefix.parent / ln.strip()
            if src.exists():
                (work / "page.png").write_bytes(src.read_bytes())
                lines[i] = "page.png"
    (work / "page.atlas").write_text("\n".join(lines), encoding="utf-8")
    js = HERE / "assets" / "spine-webgl.js"
    if not js.exists():
        raise FileNotFoundError(f"缺少 spine-webgl.js: {js}")
    (work / "spine-webgl.js").write_bytes(js.read_bytes())
    (work / "index.html").write_text(PAGE.read_text(encoding="utf-8"), encoding="utf-8")


def render_skin(prefix: str | Path, idle_out: str | Path, walk_out: str | Path | None = None,
                fps: int = 30, skin_tag: str = "", char_tag: str = "",
                facing: str = "right", max_pixels: int = 1_400_000,
                progress=None, app: QApplication | None = None) -> dict:
    """渲染一套皮肤;progress(text) 回调输出进度行,返回摘要 dict。"""
    prefix = Path(prefix)
    idle_out, walk_out = Path(idle_out), Path(walk_out) if walk_out else None
    def say(msg):
        if progress:
            progress(msg)
        print(msg, flush=True)

    if not (prefix.with_suffix(".atlas").exists() and prefix.with_suffix(".skel").exists()):
        raise FileNotFoundError(f"找不到 {prefix}.atlas / {prefix}.skel")

    work = Path(os.environ.get("SPINE_RENDER_WORK", ROOT / "temp_skeltmp"))
    _prepare_work(prefix, work)

    srv, url = _serve(str(work))
    own_app = app is None
    if own_app:
        app = QApplication.instance() or QApplication(sys.argv)
    view = QWebEngineView()
    view.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
    view.settings().setAttribute(QWebEngineSettings.JavascriptEnabled, True)
    b = Bridge(view)
    view.setUrl(QUrl(url + "index.html"))
    if not b.wait("typeof window.init === 'function'", timeout_ms=20000):
        srv.shutdown()
        raise RuntimeError("渲染页面加载失败")
    view.page().runJavaScript("window.init()")
    if not b.wait("window.__ready || /ERR/.test(__log.join(' ')) ? true : false", timeout_ms=60000):
        srv.shutdown()
        raise RuntimeError("spine-webgl 初始化超时")
    log = b.run_js("drainLog()") or ""
    if "ERR" in log:
        srv.shutdown()
        raise RuntimeError(f"运行时错误: {log}")

    animations = []
    for part in log.split(" | "):
        if part.startswith("animations="):
            animations = [a for a in part[len("animations="):].split(",") if a]
    say(f"ANIMS {json.dumps(animations)}")

    def pick(cands):
        for c in cands:
            if c in animations:
                return c
        return None

    result = {"animations": animations}
    jobs = []
    idle_anim = pick(IDLE_ANIMS)
    walk_anim = pick(WALK_ANIMS) if walk_out else None
    if idle_anim:
        jobs.append((idle_anim, idle_out, "idle"))
    if walk_anim:
        jobs.append((walk_anim, walk_out, "walk"))
    if not jobs:
        srv.shutdown()
        raise RuntimeError(f"未找到待机动画(候选 {IDLE_ANIMS})")

    for anim_name, out_dir, role in jobs:
        ret = b.run_js(
            f"setup({json.dumps(anim_name)}, {fps}, [], {max_pixels});")
        if not isinstance(ret, str) or ret.startswith("TIMEOUT"):
            srv.shutdown()
            raise RuntimeError(f"setup 失败: {ret}")
        info = json.loads(ret)
        duration = info.get("duration") or 0
        if not duration:
            continue
        n = int(round(duration * fps))
        say(f"RENDER {role} {anim_name} {n}f {info['w']}x{info['h']}")
        out_dir.mkdir(parents=True, exist_ok=True)
        dt = 1.0 / fps
        frames = []
        union = None
        for i in range(n):
            data_url = b.run_js(f"stepFrame({dt})")
            if not isinstance(data_url, str) or not data_url.startswith("data:"):
                srv.shutdown()
                raise RuntimeError(f"{role} 帧 {i} 渲染失败: {str(data_url)[:60]}")
            img = Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1]))).convert("RGBA")
            box = img.getchannel("A").getbbox()
            if box:
                union = box if union is None else (
                    min(union[0], box[0]), min(union[1], box[1]),
                    max(union[2], box[2]), max(union[3], box[3]),
                )
            frames.append(img)
            if i % 25 == 0:
                app.processEvents()
                say(f"PROGRESS {role} {i}/{n}")
        if not union:
            srv.shutdown()
            raise RuntimeError(f"{role} 所有帧全透明")
        cw, ch = union[2] - union[0], union[3] - union[1]
        mx, my = int(cw * 0.08), int(ch * 0.08)
        box = (max(0, union[0] - mx), max(0, union[1] - my),
               min(info["w"], union[2] + mx) & ~1, min(info["h"], union[3] + my) & ~1)
        w, h = box[2] - box[0], box[3] - box[1]
        for i, img in enumerate(frames):
            img.crop(box).save(out_dir / f"frame_{i:03d}.png")
        (out_dir / "meta.json").write_text(json.dumps({
            "fps": fps,
            "frame_count": n,
            "width": w,
            "height": h,
            "source": f"{prefix.name} / {anim_name} (Spine 3.8.99, spine-webgl)",
            "skin": skin_tag or prefix.name,
            "character": char_tag,
            "facing": facing,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        result[role] = {"anim": anim_name, "frames": n, "dir": str(out_dir)}
        say(f"DONE {role} {out_dir}")

    srv.shutdown()
    result["ok"] = True
    return result


def main():
    ap = argparse.ArgumentParser(description="渲染明日方舟 Spine 3.8 皮肤为序列帧")
    ap.add_argument("prefix", nargs="?", help="skel/atlas 公共路径(不含扩展名)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--anim")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--out")
    ap.add_argument("--walk-out")
    ap.add_argument("--auto", action="store_true", help="自动选择 idle/walk 动画")
    ap.add_argument("--hide", nargs="*", default=[])
    ap.add_argument("--skin", default="")
    ap.add_argument("--char", default="")
    ap.add_argument("--facing", default="right", choices=["left", "right"])
    ap.add_argument("--max-pixels", type=int, default=1_400_000)
    args = ap.parse_args()

    if args.auto:
        # 子进程模式:--prefix 已由调用方给到 build_xxx
        result = render_skin(args.prefix, args.out, args.walk_out, args.fps,
                             args.skin, args.char, args.facing, args.max_pixels)
        print("SUMMARY " + json.dumps(result, ensure_ascii=False))
        return

    if not args.prefix or not (args.out or args.list or args.anim):
        sys.exit("需要 prefix 与 --list/--out/--auto")
    app = QApplication.instance() or QApplication(sys.argv)
    if args.list or not args.anim:
        # 只列动画:复用 render_skin 前的初始化太慢,直接用一次性渲染模式
        pass
    render_skin(args.prefix, args.out, args.walk_out, args.fps,
                args.skin, args.char, args.facing, args.max_pixels)


if __name__ == "__main__":
    main()
