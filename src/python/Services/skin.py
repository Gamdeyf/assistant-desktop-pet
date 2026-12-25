"""桌宠皮肤:Spine 渲染帧序列目录的面向对象封装。

一个皮肤 = 若干动作帧目录(pet_<动作>_<键>)+ meta 约定,负责:
- 元数据(fps、原生朝向、显示名、宽高比)
- 各动作帧路径(缺失动作自动回退 idle)
- 缩放/镜像后的 QPixmap 缓存(按 动作×朝向×尺寸)

目录约定: data/sprites/pet_idle[_键] 必需,其余动作可选:
    pet_walk / pet_default / pet_sleep / pet_sit / pet_special / pet_interact
新增皮肤丢目录即可被 discover_skins 发现。
"""
import json
import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap

module = None  # 预留:与项目其它模块一致的日志入口

# 已知动作(桌宠实际使用 default/idle/walk/sleep,其余预留)
ANIMS = ("idle", "walk", "default", "sleep", "sit", "special", "interact")


def _read_meta(d: Path) -> dict:
    """读取帧目录的 meta.json,失败返回空字典。"""
    p = d / "meta.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            pass
    return {}


_CHAR_NAMES: dict = {}          # data_path -> {char_id: 中文名}


def _load_char_names(data_path: str) -> dict:
    """加载干员 ID→中文名映射(data/char_names.json),带缓存。"""
    if data_path in _CHAR_NAMES:
        return _CHAR_NAMES[data_path]
    p = Path(data_path) / "char_names.json"
    m = {}
    if p.exists():
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            m = {}
    _CHAR_NAMES[data_path] = m
    return m


class SpriteSkin:
    """一套桌宠皮肤,持有各动作帧与渲染缓存,可在窗口间复用。"""

    def __init__(self, key: str, dirs: dict, char_names: dict | None = None):
        self.key = key
        self.dirs = dict(dirs)                      # 动作名 -> Path
        idle = self.dirs.get("idle") or next(iter(self.dirs.values()))
        meta = _read_meta(idle)
        try:
            self.fps = float(meta.get("fps", 30) or 30)
        except (TypeError, ValueError):
            self.fps = 30.0
        facing = meta.get("facing", "left")
        self.facing = facing if facing in ("left", "right") else "left"
        self.name = str(meta.get("skin") or key)
        self.character = str(meta.get("character", ""))
        # 角色中文名:优先 meta 显式指定,否则按 character ID 查表
        self.char_name = str(meta.get("character_name", "")) or (
            (char_names or {}).get(self.character, "")
        )
        self._paths = {
            a: sorted(d.glob("frame_*.png")) for a, d in self.dirs.items()
        }
        # 每动作画布的锚点比例(角色中心对齐基准),缺省居中
        self._anchors = {}
        self._ratios = {}
        self._sizes = {}
        for a, d in self.dirs.items():
            meta = _read_meta(d)
            anc = meta.get("anchor")
            if isinstance(anc, (list, tuple)) and len(anc) == 2:
                try:
                    self._anchors[a] = (float(anc[0]), float(anc[1]))
                except (TypeError, ValueError):
                    self._anchors[a] = (0.5, 0.5)
            else:
                self._anchors[a] = (0.5, 0.5)
            # 每动作画布宽高比与像素尺寸(sleep 等横构图需单独适配)
            try:
                mw, mh = float(meta.get("width") or 0), float(meta.get("height") or 0)
                if mw > 0 and mh > 0:
                    self._ratios[a] = mw / mh
                    self._sizes[a] = (int(mw), int(mh))
            except (TypeError, ValueError):
                pass
        self._cache: dict[tuple, list] = {}
        self._ratio = None
        self._content_box = None

    # ---------------- 帧数据 ----------------
    def has(self, anim: str) -> bool:
        """该动作是否有独立帧目录。"""
        return bool(self._paths.get(anim))

    def anim_ratio(self, anim: str) -> float:
        """指定动作的画布宽高比;无记录时回退 idle。"""
        return self._ratios.get(anim) or self._ratios.get("idle") or self.ratio

    def size_of(self, anim: str):
        """指定动作画布像素尺寸 (w, h);无记录返回 None。"""
        return self._sizes.get(anim)

    def available_anims(self) -> list:
        return [a for a in ANIMS if self.has(a)]

    def frames(self, anim: str = "idle") -> list:
        """指定动作的帧文件列表;缺该动作时回退 idle。"""
        if self._paths.get(anim):
            return self._paths[anim]
        return self._paths.get("idle") or []

    @property
    def ratio(self) -> float:
        """人物宽高比(取 idle 首帧)。"""
        if self._ratio is None:
            first = self.frames("idle")
            img = QImage(str(first[0])) if first else QImage()
            self._ratio = (
                img.width() / img.height()
                if (not img.isNull() and img.height()) else 1.0
            )
        return self._ratio

    @property
    def content_box(self) -> tuple:
        """idle 首帧中角色可见内容(alpha非零)的归一化边界 (x0,y0,x1,y1)。

        帧图常带透明边距(统一渲染裁剪所致),布局编辑器用它在画布上
        画出贴合角色本体的框线,而不是含透明边的整图格子。
        """
        if self._content_box is None:
            box = (0.0, 0.0, 1.0, 1.0)
            first = self.frames("idle")
            if first:
                try:
                    from PIL import Image

                    alpha = Image.open(str(first[0])).getchannel("A")
                    bbox = alpha.getbbox()
                    if bbox and alpha.size[0] and alpha.size[1]:
                        box = (
                            bbox[0] / alpha.size[0], bbox[1] / alpha.size[1],
                            bbox[2] / alpha.size[0], bbox[3] / alpha.size[1],
                        )
                except Exception:
                    pass
            self._content_box = box
        return self._content_box

    # ---------------- 渲染缓存 ----------------
    def pixmaps(self, anim: str, facing: str, w: int, h: int) -> list:
        """缩放并按需镜像的帧列表;目标朝向 != 原生朝向时水平镜像。"""
        if facing not in ("left", "right"):
            facing = self.facing
        key = (anim, facing, w, h)
        cached = self._cache.get(key)
        if cached is None:
            cached = self._compose(anim, self.frames(anim), facing, w, h)
            if len(self._cache) > 32:  # 控制尺寸档位数,防止无限增长
                self._cache.clear()
            self._cache[key] = cached
        return cached

    def prewarm(self, w: int, h: int):
        """预热当前有帧的动作×朝向组合。"""
        for anim in self.available_anims() or ["idle"]:
            for facing in ("left", "right"):
                self.pixmaps(anim, facing, w, h)

    def clear_cache(self):
        self._cache.clear()

    def _compose(self, anim: str, paths, facing: str, w: int, h: int) -> list:
        """缩放帧并合成到统一尺寸画布,按锚点对齐(动作切换角色不跳位)。"""
        from PySide6.QtGui import QPainter

        mirror = facing != self.facing
        ax, ay = self._anchors.get(anim, (0.5, 0.5))
        if mirror:
            ax = 1.0 - ax
        out = []
        for path in paths:
            pix = QPixmap(str(path))
            if pix.isNull():
                continue
            if mirror:
                pix = QPixmap.fromImage(pix.toImage().mirrored(True, False))
            scaled = pix.scaled(
                w, h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            canvas = QPixmap(w, h)
            canvas.fill(Qt.GlobalColor.transparent)
            painter = QPainter(canvas)
            # 锚点只管水平(翻转轴居中);垂直保持图片原位,
            # 否则质心居中会把脚底抬高,与输入框之间出现空档
            painter.drawPixmap(
                int(w / 2 - ax * scaled.width()),
                int((h - scaled.height()) / 2),
                scaled,
            )
            painter.end()
            out.append(canvas)
        return out

    def __repr__(self):
        counts = {a: len(p) for a, p in self._paths.items()}
        return f"<SpriteSkin {self.key} {counts} facing={self.facing} fps={self.fps}>"


def _split_dir_name(name: str):
    """解析帧目录名:返回 (动作, 皮肤后缀) 或 None。"""
    m = re.fullmatch(r"pet_(idle|walk|default|sleep|sit|special|interact)(_.+)?", name)
    if m:
        return m.group(1), (m.group(2) or "")
    if name == "pet_idle":
        return "idle", ""
    return None


def discover_skins(data_path: str) -> dict:
    """扫描 sprites 目录,返回 {皮肤键: SpriteSkin}。"""
    root = Path(data_path) / "sprites"
    collected: dict = {}
    if not root.exists():
        return {}
    char_names = _load_char_names(data_path)
    for d in sorted(root.glob("pet_*")):
        if not d.is_dir() or not any(d.glob("frame_*.png")):
            continue
        parsed = _split_dir_name(d.name)
        if not parsed:
            continue
        anim, suffix = parsed
        key = suffix.lstrip("_") or "default"
        collected.setdefault(key, {})[anim] = d
    # idle 目录是主皮肤(缓存/元数据来源),没有 idle 的孤立动作目录跳过
    return {
        k: SpriteSkin(k, dirs, char_names)
        for k, dirs in collected.items() if dirs.get("idle")
    }
