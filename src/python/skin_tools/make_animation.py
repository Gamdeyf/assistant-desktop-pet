"""去重帧并生成平滑循环动画(GIF / MP4)

录制实际约 29fps,却被抽成 60fps,导致大量重复帧、播放一顿一顿。
这里按 SSIM 去掉连续重复帧,再用真实帧率合成动画。

用法:
    python src/python/make_animation.py --start 1 --end 159 --output loop.gif
"""
import argparse
import shutil
import subprocess
from pathlib import Path

import numpy as np
from imageio_ffmpeg import get_ffmpeg_exe
from PIL import Image
from skimage.metrics import structural_similarity

# 兼容从任意工作目录运行:把包根(src/python)加入模块搜索路径
import sys as _sys, pathlib as _pathlib
_PKG_ROOT = str(_pathlib.Path(__file__).resolve().parents[1])
if _PKG_ROOT not in _sys.path:
    _sys.path.insert(0, _PKG_ROOT)

from Modules.Stream import Module

module = Module("make_animation")
module.log_write("module loaded")

FFMPEG = get_ffmpeg_exe()
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_IN = (
    PROJECT_ROOT / "data" / "recordings" / "20261027_203853" / "cutout_anime_stable"
)


def gray_small(path: Path, size=(128, 128)):
    with Image.open(path) as img:
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        canvas.alpha_composite(rgba)
        gray = canvas.convert("L").resize(size, Image.Resampling.BILINEAR)
    return np.asarray(gray, dtype=np.float32) / 255.0


def main():
    parser = argparse.ArgumentParser(description="去重帧并生成循环动画")
    parser.add_argument("--input", type=Path, default=DEFAULT_IN)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=159)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--width", type=int, default=240)
    parser.add_argument("--fps", type=int, default=29)
    parser.add_argument("--dedup", type=float, default=0.9995, help="相邻帧 SSIM 超过该值视为重复")
    args = parser.parse_args()

    files = sorted(args.input.glob("*.png"))[args.start - 1 : args.end]
    if not files:
        print("没有找到图片")
        return

    # 去重:和上一张保留的帧比较
    kept = []
    last = None
    for path in files:
        g = gray_small(path)
        if last is None or structural_similarity(
            last, g, data_range=1.0
        ) < args.dedup:
            kept.append(path)
            last = g

    print(f"输入帧: {len(files)} | 去重后: {len(kept)} | 估算帧率: {len(kept) / (len(files) / 60):.1f}")

    # 统一白底画布
    sizes = [Image.open(p).size for p in kept]
    width = max(s[0] for s in sizes) + 12
    height = max(s[1] for s in sizes) + 12

    temp = args.input.parent / "_anim_frames"
    if temp.exists():
        shutil.rmtree(temp)
    temp.mkdir(parents=True)

    for i, path in enumerate(kept, 1):
        with Image.open(path) as img:
            rgba = img.convert("RGBA")
            canvas = Image.new("RGBA", (width, height), (255, 255, 255, 255))
            canvas.alpha_composite(
                rgba, ((width - rgba.width) // 2, (height - rgba.height) // 2)
            )
            canvas.convert("RGB").save(temp / f"frame_{i:06d}.png")

    output = args.output or (args.input.parent / "loop_smooth.gif")
    output = output.resolve()
    gif_path = output.with_suffix(".gif")
    mp4_path = output.with_suffix(".mp4")

    gif_filter = (
        f"scale={args.width}:-1:flags=lanczos,"
        "split[s0][s1];[s0]palettegen=stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=bayer"
    )
    subprocess.run(
        [
            FFMPEG, "-y", "-loglevel", "error", "-framerate", str(args.fps),
            "-i", str(temp / "frame_%06d.png"), "-vf", gif_filter,
            "-loop", "0", str(gif_path),
        ],
        check=True,
    )
    subprocess.run(
        [
            FFMPEG, "-y", "-loglevel", "error", "-framerate", str(args.fps),
            "-i", str(temp / "frame_%06d.png"),
            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            str(mp4_path),
        ],
        check=True,
    )
    shutil.rmtree(temp)

    print(f"GIF: {gif_path} ({gif_path.stat().st_size / 1024 / 1024:.2f} MB)")
    print(f"MP4: {mp4_path} ({mp4_path.stat().st_size / 1024 / 1024:.2f} MB)")


if __name__ == "__main__":
    main()
