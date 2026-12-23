"""找出与第一张最相似的三个「局部极大值」帧

用法:
    python src/python/find_similar.py
    python src/python/find_similar.py --input DIR --distance 30 --top 3
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks
from skimage.metrics import structural_similarity

# 兼容从任意工作目录运行:把包根(src/python)加入模块搜索路径
import sys as _sys, pathlib as _pathlib
_PKG_ROOT = str(_pathlib.Path(__file__).resolve().parents[1])
if _PKG_ROOT not in _sys.path:
    _sys.path.insert(0, _PKG_ROOT)

from Modules.Stream import Module

module = Module("find_similar")
module.log_write("module loaded")

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DIR = PROJECT_ROOT / "data" / "recordings" / "20261027_203853" / "cutout_anime"


def load_gray(path: Path, size=(128, 128)) -> np.ndarray:
    """透明背景合成到白色,再缩成灰度图。"""
    with Image.open(path) as img:
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        canvas.alpha_composite(rgba)
        gray = canvas.convert("L").resize(size, Image.Resampling.BILINEAR)
    return np.asarray(gray, dtype=np.float32) / 255.0


def main():
    parser = argparse.ArgumentParser(description="找与第一张相似的局部极大值")
    parser.add_argument("--input", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--distance", type=int, default=30, help="峰之间的最小间隔")
    parser.add_argument("--prominence", type=float, default=0.005)
    parser.add_argument("--top", type=int, default=3)
    args = parser.parse_args()

    files = sorted(args.input.glob("*.png"))
    if len(files) < 2:
        print("图片不足")
        return

    print(f"目录: {args.input}")
    print(f"图片数量: {len(files)} | 基准: {files[0].name}")

    base = load_gray(files[0])
    scores = np.zeros(len(files), dtype=np.float32)
    for i, path in enumerate(files):
        gray = load_gray(path)
        scores[i] = structural_similarity(base, gray, data_range=1.0)

    # 平滑,避免抖动导致虚假峰
    smooth = gaussian_filter1d(scores, sigma=2.0)

    peaks, props = find_peaks(
        smooth,
        distance=max(1, args.distance),
        prominence=args.prominence,
    )
    # 排除开场附近与第一张几乎重复的峰
    peaks = np.array([p for p in peaks if p > args.distance])
    if len(peaks) > 0:
        order = np.argsort(smooth[peaks])[::-1]
        peaks = peaks[order]

    print("\n局部极大值(按相似度排序):")
    picked = []
    for p in peaks:
        picked.append(int(p))
        if len(picked) >= args.top:
            break

    if picked:
        for rank, p in enumerate(picked, 1):
            print(
                f"{rank}. {files[p].name}  index={p + 1}  "
                f"相似度={scores[p]:.6f}"
            )
    else:
        print("没有找到明显峰值,退回全局最相似的前几张:")

    # 同时给出全局最相似(排除第一张)
    order = np.argsort(scores[1:])[::-1][: args.top] + 1
    print("\n全局最相似(不含第一张):")
    for rank, p in enumerate(order, 1):
        print(f"{rank}. {files[p].name}  index={p + 1}  相似度={scores[p]:.6f}")


if __name__ == "__main__":
    main()
