"""把抠图帧去重并裁成统一尺寸的透明序列,供桌宠播放。

用法:
    python src/python/make_sprite.py --start 1 --end 159 \
        --input data/recordings/20261027_203853/cutout_anime_isnet \
        --output data/sprites/pet_idle
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity

# 兼容从任意工作目录运行:把包根(src/python)加入模块搜索路径
import sys as _sys, pathlib as _pathlib
_PKG_ROOT = str(_pathlib.Path(__file__).resolve().parents[1])
if _PKG_ROOT not in _sys.path:
    _sys.path.insert(0, _PKG_ROOT)

from Modules.Stream import Module

module = Module("make_sprite")
module.log_write("module loaded")

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def gray_small(path: Path, size=(128, 128)):
    with Image.open(path) as img:
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        canvas.alpha_composite(rgba)
        gray = canvas.convert("L").resize(size, Image.Resampling.BILINEAR)
    return np.asarray(gray, dtype=np.float32) / 255.0


def union_bbox(paths, pad: int):
    x0 = y0 = 10**9
    x1 = y1 = 0
    for path in paths:
        with Image.open(path) as img:
            box = img.getchannel("A").getbbox()
        if box is None:
            continue
        x0 = min(x0, box[0])
        y0 = min(y0, box[1])
        x1 = max(x1, box[2])
        y1 = max(y1, box[3])

    with Image.open(paths[0]) as img:
        width, height = img.size

    return (
        max(0, x0 - pad),
        max(0, y0 - pad),
        min(width, x1 + pad),
        min(height, y1 + pad),
    )


def main():
    parser = argparse.ArgumentParser(description="生成透明桌宠序列帧")
    parser.add_argument(
        "--input",
        type=Path,
        default=PROJECT_ROOT
        / "data"
        / "recordings"
        / "20261027_203853"
        / "cutout_anime_isnet",
    )
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "data" / "sprites" / "pet_idle"
    )
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=159)
    parser.add_argument("--pad", type=int, default=4)
    parser.add_argument("--dedup", type=float, default=0.9995)
    parser.add_argument("--source-fps", type=float, default=60.0)
    parser.add_argument("--webp", action="store_true", default=True)
    args = parser.parse_args()

    files = sorted(args.input.glob("*.png"))[args.start - 1 : args.end]
    if not files:
        print("没有找到图片")
        return

    kept = []
    last = None
    for path in files:
        g = gray_small(path)
        if last is None or structural_similarity(
            last, g, data_range=1.0
        ) < args.dedup:
            kept.append(path)
            last = g

    fps = len(kept) / (len(files) / args.source_fps)

    box = union_bbox(kept, args.pad)
    with Image.open(kept[0]) as first:
        size = (box[2] - box[0], box[3] - box[1])

    args.output.mkdir(parents=True, exist_ok=True)
    for old in args.output.glob("frame_*.png"):
        old.unlink()

    frames = []
    for i, path in enumerate(kept, 1):
        with Image.open(path) as img:
            frame = img.convert("RGBA").crop(box)
        frame.save(args.output / f"frame_{i:04d}.png")
        frames.append(frame)

    meta = {
        "fps": round(fps, 2),
        "count": len(frames),
        "size": list(size),
        "crop": list(box),
        "source": str(args.input),
        "start": args.start,
        "end": args.end,
        "dedup": args.dedup,
    }
    (args.output / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if args.webp:
        frames[0].save(
            args.output / "idle.webp",
            save_all=True,
            append_images=frames[1:],
            duration=round(1000 / fps),
            loop=0,
            lossless=True,
            quality=100,
            method=4,
        )

    print(f"输出: {args.output}")
    print(
        f"帧数: {len(frames)} | 尺寸: {size[0]}x{size[1]} | "
        f"fps: {fps:.2f} | 裁剪框: {box}"
    )


if __name__ == "__main__":
    main()
