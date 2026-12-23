"""对已抠好的帧做逐帧平移对齐,消除人物整体晃动

用法:
    python src/python/align_frames.py
    python src/python/align_frames.py --input DIR --output DIR
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from skimage.registration import phase_cross_correlation

# 兼容从任意工作目录运行:把包根(src/python)加入模块搜索路径
import sys as _sys, pathlib as _pathlib
_PKG_ROOT = str(_pathlib.Path(__file__).resolve().parents[1])
if _PKG_ROOT not in _sys.path:
    _sys.path.insert(0, _PKG_ROOT)

from Modules.Stream import Module

module = Module("align_frames")
module.log_write("module loaded")

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_IN = (
    PROJECT_ROOT / "data" / "recordings" / "20261027_203853" / "cutout_anime_stable"
)


def pad_rgba(rgba: Image.Image, pad: int) -> Image.Image:
    canvas = Image.new(
        "RGBA", (rgba.width + 2 * pad, rgba.height + 2 * pad), (255, 255, 255, 0)
    )
    canvas.alpha_composite(rgba, (pad, pad))
    return canvas


def to_small_mask(alpha: np.ndarray, size: int):
    """缩小 alpha 方便做相位相关。"""
    h, w = alpha.shape
    scale = min(1.0, size / max(h, w))
    sw, sh = max(1, int(w * scale)), max(1, int(h * scale))
    small = Image.fromarray(alpha).resize((sw, sh), Image.Resampling.BILINEAR)
    return np.asarray(small, dtype=np.float32) / 255.0, h / sh, w / sw


def main():
    parser = argparse.ArgumentParser(description="逐帧平移对齐")
    parser.add_argument("--input", type=Path, default=DEFAULT_IN)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--pad", type=int, default=80)
    parser.add_argument("--margin", type=int, default=8)
    parser.add_argument("--max-shift", type=float, default=80)
    args = parser.parse_args()

    output = args.output or (args.input.parent / (args.input.name + "_aligned"))
    output.mkdir(parents=True, exist_ok=True)

    files = sorted(args.input.glob("*.png"))
    if not files:
        print("没有输入图片")
        return

    # 基准帧
    ref_img = pad_rgba(Image.open(files[0]).convert("RGBA"), args.pad)
    ref_rgba = np.asarray(ref_img)
    ref_alpha = ref_rgba[..., 3]
    ref_small, _, _ = to_small_mask(ref_alpha, 256)
    ref_small_shape = ref_small.shape

    ys, xs = np.where(ref_alpha > 0)
    x0 = max(0, int(xs.min()) - args.margin)
    y0 = max(0, int(ys.min()) - args.margin)
    x1 = min(ref_alpha.shape[1] - 1, int(xs.max()) + args.margin)
    y1 = min(ref_alpha.shape[0] - 1, int(ys.max()) + args.margin)

    print(f"输入: {args.input}")
    print(f"输出: {output}")
    print(f"帧数: {len(files)} | 对齐基准: {files[0].name} | 输出框: {(x0, y0, x1, y1)}")

    shifts = []
    for i, path in enumerate(files):
        img = pad_rgba(Image.open(path).convert("RGBA"), args.pad)
        rgba = np.asarray(img)
        alpha = rgba[..., 3]

        small, sy, sx = to_small_mask(alpha, 256)
        if small.shape != ref_small_shape:
            small = np.asarray(
                Image.fromarray((small * 255).astype(np.uint8)).resize(
                    (ref_small_shape[1], ref_small_shape[0]),
                    Image.Resampling.BILINEAR,
                ),
                dtype=np.float32,
            ) / 255.0
            sy = h_scale = alpha.shape[0] / small.shape[0]
            sx = alpha.shape[1] / small.shape[1]

        # 返回的是把当前帧对齐到基准帧需要的位移
        shift, _, _ = phase_cross_correlation(
            ref_small, small, upsample_factor=10, normalization=None
        )
        dy, dx = float(shift[0] * sy), float(shift[1] * sx)

        if abs(dy) > args.max_shift or abs(dx) > args.max_shift:
            dy, dx = 0.0, 0.0

        if abs(dy) >= 0.5 or abs(dx) >= 0.5:
            channels = [
                ndimage.shift(
                    rgba[..., c],
                    (dy, dx),
                    order=0,
                    mode="constant",
                    cval=0 if c == 3 else 255,
                )
                for c in range(4)
            ]
            rgba = np.stack(channels, axis=-1)

        shifts.append((dx, dy))
        cropped = Image.fromarray(rgba[y0 : y1 + 1, x0 : x1 + 1], mode="RGBA")
        cropped.save(output / path.name, optimize=False)

        if (i + 1) % 50 == 0:
            print(f"进度 {i + 1}/{len(files)}")

    arr = np.array(shifts)
    print(
        "位移范围 dx: %.1f ~ %.1f, dy: %.1f ~ %.1f"
        % (arr[:, 0].min(), arr[:, 0].max(), arr[:, 1].min(), arr[:, 1].max())
    )
    print("完成:", output)


if __name__ == "__main__":
    main()
