"""批量抠图:按背景色去除 -> 裁剪到内容 -> 透明 PNG

适用于背景与主体颜色对比明显的画面(如漫画人物)。

用法:
    python src/python/cutout_tool.py                 # 处理最新录屏 frames 全部
    python src/python/cutout_tool.py --limit 5       # 只处理前 5 张
    python src/python/cutout_tool.py --input DIR --output DIR
    python src/python/cutout_tool.py --bg 255,255,255 --soft 30,60 --padding 2

参数:
    --input     输入帧目录,默认取 data/recordings 下最新的 frames/
    --output    输出目录,默认输入目录同级的 cutout/
    --bg        固定背景色,格式 "255,255,255" 或 "#ffffff";默认按四角自动估计
    --soft      软边缘阈值 "低,高",默认 "30,60"
    --padding   裁剪时四周保留像素,默认 2
    --limit     最多处理多少张,0 为全部
    --skip-existing  跳过已存在的输出文件
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image

# 兼容从任意工作目录运行:把包根(src/python)加入模块搜索路径
import sys as _sys, pathlib as _pathlib
_PKG_ROOT = str(_pathlib.Path(__file__).resolve().parents[1])
if _PKG_ROOT not in _sys.path:
    _sys.path.insert(0, _PKG_ROOT)

from Modules.Stream import Module

module = Module("cutout_tool")
module.log_write("module loaded")

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ROOT = PROJECT_ROOT / "data" / "recordings"


def latest_frames_dir() -> Path | None:
    candidates = [
        p for p in DEFAULT_ROOT.glob("*/frames") if p.is_dir()
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def parse_bg(text: str) -> np.ndarray:
    text = text.strip()
    if text.startswith("#"):
        h = text[1:]
        return np.array(
            [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=np.float32
        )
    return np.array([float(x) for x in text.split(",")], dtype=np.float32)


def estimate_bg(arr: np.ndarray) -> np.ndarray:
    """取四角区域的中位色作为背景色。"""
    h, w, _ = arr.shape
    s = max(8, min(h, w) // 20)
    corners = np.concatenate(
        [
            arr[:s, :s].reshape(-1, 3),
            arr[:s, -s:].reshape(-1, 3),
            arr[-s:, :s].reshape(-1, 3),
            arr[-s:, -s:].reshape(-1, 3),
        ]
    )
    return np.median(corners, axis=0)


def process_image(
    image: Image.Image,
    fixed_bg: np.ndarray | None,
    soft_low: float,
    soft_high: float,
    padding: int,
):
    arr = np.asarray(image.convert("RGB"), dtype=np.float32)
    bg = fixed_bg if fixed_bg is not None else estimate_bg(arr)

    # 与背景色的距离:越远越像前景
    dist = np.sqrt(((arr - bg) ** 2).sum(axis=2))
    high = max(soft_high, soft_low + 1)
    alpha = np.clip((dist - soft_low) / (high - soft_low), 0.0, 1.0) * 255.0
    alpha = alpha.astype(np.uint8)

    mask = alpha > 0
    if not mask.any():
        return None, bg, 0.0

    ys, xs = np.where(mask)
    y0 = max(0, int(ys.min()) - padding)
    y1 = min(arr.shape[0] - 1, int(ys.max()) + padding)
    x0 = max(0, int(xs.min()) - padding)
    x1 = min(arr.shape[1] - 1, int(xs.max()) + padding)

    rgba = np.dstack([arr.astype(np.uint8), alpha])
    cropped = Image.fromarray(rgba[y0 : y1 + 1, x0 : x1 + 1], mode="RGBA")
    ratio = float(mask.mean())
    return cropped, bg, ratio


def main():
    parser = argparse.ArgumentParser(description="批量抠图(背景色去除 + 裁剪 + 透明)")
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--bg", type=str, default=None)
    parser.add_argument("--soft", type=str, default="30,60")
    parser.add_argument("--padding", type=int, default=2)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--skip-existing", action="store_true")
    args = parser.parse_args()

    input_dir = args.input or latest_frames_dir()
    if input_dir is None or not input_dir.is_dir():
        print("找不到输入目录,请用 --input 指定")
        return

    output_dir = args.output or (input_dir.parent / "cutout")
    output_dir.mkdir(parents=True, exist_ok=True)

    fixed_bg = parse_bg(args.bg) if args.bg else None
    try:
        soft_low, soft_high = (float(x) for x in args.soft.split(","))
    except ValueError:
        print('--soft 格式应为 "30,60"')
        return

    files = sorted(input_dir.glob("*.png"))
    if args.limit > 0:
        files = files[: args.limit]

    print(f"输入: {input_dir}")
    print(f"输出: {output_dir}")
    print(f"图片数量: {len(files)} | 背景: {'自动估计' if fixed_bg is None else fixed_bg}")

    done = 0
    failed = 0
    for i, path in enumerate(files, 1):
        out_path = output_dir / path.name
        if args.skip_existing and out_path.exists():
            continue

        try:
            with Image.open(path) as img:
                result, bg, ratio = process_image(
                    img, fixed_bg, soft_low, soft_high, args.padding
                )
            if result is None:
                failed += 1
                print(f"[跳过] {path.name}: 没有检测到前景")
                continue

            result.save(out_path, optimize=False)
            done += 1

            if i <= 3:
                print(
                    f"[示例] {path.name}: 背景≈{bg.astype(int).tolist()} "
                    f"前景占比={ratio:.1%} 输出尺寸={result.size}"
                )
        except Exception as e:
            failed += 1
            print(f"[失败] {path.name}: {e}")

        if i % 100 == 0:
            print(f"进度 {i}/{len(files)}")

    print(f"完成: 成功 {done} 张,失败/跳过 {failed} 张")


if __name__ == "__main__":
    main()
