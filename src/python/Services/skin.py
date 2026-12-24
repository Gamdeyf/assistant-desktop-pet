"""桌宠皮肤:Spine 渲染帧序列目录的面向对象封装。

一个皮肤 = idle/walk 两个帧目录(+meta.json),负责:
- 元数据(fps、原生朝向、显示名、宽高比)
- 帧路径列表
- 缩放/镜像后的 QPixmap 缓存(按 动作×朝向×尺寸)

目录约定: data/sprites/pet_idle[_键] 与 pet_walk[_键],
新增皮肤丢目录即可被 discover_skins 发现。
"""
import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap

module = None  # 模块级 logger 在 Stream 初始化后获取


ANIMS = ("idle", "walk")


def _read_meta(d: Path) -> dict:
    """读取帧目录的 meta.json,失败返回空字典。"""
    p = d / "meta.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            pass
    return {}


class SpriteSkin:
    """一套桌宠皮肤,持有自己的帧缓存,可在窗口间复用。"""

    def __init__(self, key: str, idle_dir: Path, walk_dir: Path):
        self.key = key
        self.dirs = {"idle": idle_dir, "walk": walk_dir}
        meta = _read_meta(idle_dir) or _read_meta(walk_dir)
        try:
            self.fps = float(meta.get("fps", 30) or 30)
        except (TypeError, ValueError):
            self.fps = 30.0
        facing = meta.get("facing", "left")
        self.facing = facing if facing in ("left", "right") else "left"
        self.name = str(meta.get("skin") or key)
        self.character = str(meta.get("character", ""))
        self._paths = {a: sorted(self.dirs[a].glob("frame_*.png")) for a in ANIMS}
        self._cache: dict[tuple, list] = {}
        self._ratio = None  # 首帧宽高比,懒加载

    # ---------------- 帧数据 ----------------
    def frames(self, anim: str = "idle") -> list:
        """指定动作的帧文件列表;缺 walk 帧时回退 idle。"""
        return self._paths.get(anim) or self._paths["idle"]

    @property
    def ratio(self) -> float:
        """人物宽高比(取 idle 首帧)。"""
        if self._ratio is None:
            first = self.frames("idle")
            img = QImage(str(first[0])) if first else QImage()
            self._ratio = img.width() / img.height() if (not img.isNull() and img.height()) else 1.0
        return self._ratio

    # ---------------- 渲染缓存 ----------------
    def pixmaps(self, anim: str, facing: str, w: int, h: int) -> list:
        """缩放并按需镜像的帧列表;目标朝向 != 原生朝向时水平镜像。"""
        if facing not in ("left", "right"):
            facing = self.facing
        key = (anim, facing, w, h)
        cached = self._cache.get(key)
        if cached is None:
            cached = self._compose(self.frames(anim), facing, w, h)
            if len(self._cache) > 24:  # 控制尺寸档位数,防止无限增长
                self._cache.clear()
            self._cache[key] = cached
        return cached

    def prewarm(self, w: int, h: int):
        """预热全部动作×朝向缓存,避免首次切换卡顿。"""
        for anim in ANIMS:
            for facing in ("left", "right"):
                self.pixmaps(anim, facing, w, h)

    def clear_cache(self):
        self._cache.clear()

    def _compose(self, paths, facing: str, w: int, h: int) -> list:
        out = []
        for path in paths:
            pix = QPixmap(str(path))
            if pix.isNull():
                continue
            pix = pix.scaled(
                w, h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            if facing != self.facing:
                pix = QPixmap.fromImage(pix.toImage().mirrored(True, False))
            out.append(pix)
        return out

    def __repr__(self):
        return f"<SpriteSkin {self.key} idle={len(self.frames('idle'))} walk={len(self.frames('walk'))} facing={self.facing} fps={self.fps}>"


def discover_skins(data_path: str) -> dict:
    """扫描 sprites 目录,返回 {皮肤键: SpriteSkin},walk 缺失自动回退 idle。"""
    root = Path(data_path) / "sprites"
    skins = {}
    if not root.exists():
        return skins
    for d in sorted(root.glob("pet_idle*")):
        if not any(d.glob("frame_*.png")):
            continue
        suffix = d.name[len("pet_idle"):]          # "" / "_boc4" / "_logos_sale21"
        key = suffix.lstrip("_") or "default"
        walk = root / f"pet_walk{suffix}"
        if not any(walk.glob("frame_*.png")):
            walk = d
        skins[key] = SpriteSkin(key, d, walk)
    return skins
