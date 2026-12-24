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

# 动作角色 -> 游戏动画候选名(按优先级)
ANIM_CANDIDATES = {
    "idle": ("Relax", "idle", "Idle", "Default"),
    "walk": ("Move", "walk", "Walk", "Run"),
    "default": ("Default",),
    "sleep": ("Sleep", "sleep"),
    "sit": ("Sit", "sit"),
    "special": ("Special",),
    "interact": ("Interact",),
}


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


def render_skin(prefix: str | Path,
                idle_out: str | Path = None, walk_out: str | Path = None,
                fps: int = 30, skin_tag: str = "", char_tag: str = "",
                facing: str = "right", max_pixels: int = 1_400_000,
                progress=None, app: QApplication | None = None,
                list_only: bool = False, outs: dict | None = None,
                overrides: dict | None = None) -> dict:
    """渲染一套皮肤;progress(text) 回调输出进度行,返回摘要 dict。

    outs 为 {角色: 输出目录};idle_out/walk_out 为兼容简写。
    list_only=True 时只初始化并返回动画名,不渲染。
    """
    prefix = Path(prefix)
    if outs is None:
        outs = {}
        if idle_out:
            outs["idle"] = idle_out
        if walk_out:
            outs["walk"] = walk_out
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
    say(f"ANIMS {json.dumps(animations, ensure_ascii=False)}")
    if list_only:
        srv.shutdown()
        return {"animations": animations, "ok": True}

    def pick(cands):
        for c in cands:
            if c in animations:
                return c
        return None

    result = {"animations": animations}
    jobs = []
    for role, out in outs.items():
        cands = ANIM_CANDIDATES.get(role)
        if not cands or out is None:
            continue
        anim_name = (overrides or {}).get(role) or pick(cands)
        if anim_name and (anim_name in animations or role in (overrides or {})):
            jobs.append((anim_name, Path(out), role))
    if not jobs:
        srv.shutdown()
        raise RuntimeError(f"未找到任何可渲染动画(候选 {list(ANIM_CANDIDATES)})")

    # 1) 探测:逐动画量原始世界包围盒,跨动画统一标度与锚点
    gbx = gby = 1e9
    gbX = gbY = -1e9
    metas = {}
    for anim_name, out_dir, role in jobs:
        ret = b.run_js(f"setup({json.dumps(anim_name)}, {fps}, [], {max_pixels});")
        if not isinstance(ret, str) or ret.startswith("TIMEOUT"):
            srv.shutdown()
            raise RuntimeError(f"setup 失败: {ret}")
        info = json.loads(ret)
        metas[role] = (anim_name, out_dir, info)
        gbx = min(gbx, info["bx"]); gby = min(gby, info["by"])
        gbX = max(gbX, info["bX"]); gbY = max(gbY, info["bY"])

    gw, gh = max(1.0, gbX - gbx), max(1.0, gbY - gby)
    scale = min(1280 * 0.95 / gw, 960 * 0.95 / gh, 2.0)
    gcx, gcy = (gbx + gbX) / 2, (gby + gbY) / 2
    say(f"GLOBAL box={gbx:.0f},{gby:.0f},{gbX:.0f},{gbY:.0f} scale={scale:.3f}")

    # 2) 统一标度/锚点渲染,帧 PNG 字节暂存
    dt = 1.0 / fps
    role_frames = {}
    for role, (anim_name, out_dir, info) in metas.items():
        n = max(1, int(round((info.get("duration") or 0) * fps)))
        fixed = json.dumps({"scale": scale, "gcx": gcx, "gcy": gcy})
        b.run_js(f"setup({json.dumps(anim_name)}, {fps}, [], {max_pixels}, {fixed});")
        say(f"RENDER {role} {anim_name} {n}f")
        datas = []
        for i in range(n):
            data_url = b.run_js(f"stepFrame({dt})")
            if not isinstance(data_url, str) or not data_url.startswith("data:"):
                srv.shutdown()
                raise RuntimeError(f"{role} 帧 {i} 渲染失败: {str(data_url)[:60]}")
            datas.append(base64.b64decode(data_url.split(",", 1)[1]))
            if i % 25 == 0:
                app.processEvents()
                say(f"PROGRESS {role} {i}/{n}")
        role_frames[role] = datas

    # 3) 全局裁剪框:跨所有角色取并集,保证各动作画布同尺寸同锚点
    union = None
    canvas_size = None
    for datas in role_frames.values():
        for d in datas:
            img = Image.open(io.BytesIO(d))
            canvas_size = img.size
            box = img.getchannel("A").getbbox()
            if box:
                union = box if union is None else (
                    min(union[0], box[0]), min(union[1], box[1]),
                    max(union[2], box[2]), max(union[3], box[3]),
                )
    if not union:
        srv.shutdown()
        raise RuntimeError("所有帧全透明,渲染异常")
    cw, ch = union[2] - union[0], union[3] - union[1]
    mx, my = int(cw * 0.08), int(ch * 0.08)
    box = (max(0, union[0] - mx), max(0, union[1] - my),
           min(canvas_size[0], union[2] + mx) & ~1,
           min(canvas_size[1], union[3] + my) & ~1)
    w, h = box[2] - box[0], box[3] - box[1]

    # 4) 按角色统一裁剪保存
    for role, (anim_name, out_dir, info) in metas.items():
        out_dir.mkdir(parents=True, exist_ok=True)
        datas = role_frames[role]
        for i, d in enumerate(datas):
            Image.open(io.BytesIO(d)).convert("RGBA").crop(box).save(
                out_dir / f"frame_{i:03d}.png")
        (out_dir / "meta.json").write_text(json.dumps({
            "fps": fps,
            "frame_count": len(datas),
            "width": w,
            "height": h,
            "source": f"{prefix.name} / {anim_name} (Spine 3.8.99, spine-webgl)",
            "skin": skin_tag or prefix.name,
            "character": char_tag,
            "facing": facing,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        result[role] = {"anim": anim_name, "frames": len(datas), "dir": str(out_dir)}
        say(f"DONE {role} {out_dir}")

    srv.shutdown()
    result["ok"] = True
    return result


def main():
    ap = argparse.ArgumentParser(description="渲染明日方舟 Spine 3.8 皮肤为序列帧")
    ap.add_argument("prefix", nargs="?", help="skel/atlas 公共路径(不含扩展名)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--anim", help="单动作模式:指定动画名")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--out")
    ap.add_argument("--walk-out")
    ap.add_argument("--auto", action="store_true", help="自动按角色映射动画,配合 --key/--roles")
    ap.add_argument("--key", help="皮肤键名,输出到 data/sprites/pet_<角色>_<键>")
    ap.add_argument("--roles", default="idle,walk", help="auto 模式渲染的角色集合")
    ap.add_argument("--hide", nargs="*", default=[])
    ap.add_argument("--skin", default="")
    ap.add_argument("--char", default="")
    ap.add_argument("--facing", default="right", choices=["left", "right"])
    ap.add_argument("--max-pixels", type=int, default=1_400_000)
    args = ap.parse_args()

    if args.list:
        result = render_skin(args.prefix, list_only=True)
        print("SUMMARY " + json.dumps(result, ensure_ascii=False))
        return
    if args.auto:
        if not args.key:
            sys.exit("--auto 需要 --key")
        sprites = ROOT / "data" / "sprites"
        outs = {r.strip(): str(sprites / f"pet_{r.strip()}_{args.key}")
                for r in args.roles.split(",") if r.strip() in ANIM_CANDIDATES}
        result = render_skin(args.prefix, fps=args.fps,
                             skin_tag=args.skin or args.key, char_tag=args.char,
                             facing=args.facing, max_pixels=args.max_pixels,
                             outs=outs)
        print("SUMMARY " + json.dumps(result, ensure_ascii=False))
        return
    if not args.anim or not args.out:
        sys.exit("需要 --list / --auto / (--anim 与 --out)")

    result = render_skin(args.prefix, fps=args.fps, skin_tag=args.skin,
                         char_tag=args.char, facing=args.facing,
                         max_pixels=args.max_pixels,
                         outs={"idle": args.out, "walk": args.walk_out},
                         overrides={"idle": args.anim})
    print("SUMMARY " + json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
