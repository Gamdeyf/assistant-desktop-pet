"""批量抠动漫人物:rembg 分割 -> 保留最大主体 -> 裁剪 -> 透明 PNG

默认使用 u2netp 小模型(4.5MB),对这张游戏截图里的中间人物效果不错。

用法:
    python src/python/anime_cutout.py                  # 处理最新录屏 frames 全部
    python src/python/anime_cutout.py --limit 5        # 先试 5 张
    python src/python/anime_cutout.py --input DIR --output DIR
    python src/python/anime_cutout.py --model isnet-anime
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from rembg import new_session, remove
from scipy import ndimage
from scipy.ndimage import gaussian_filter

# 兼容从任意工作目录运行:把包根(src/python)加入模块搜索路径
import sys as _sys, pathlib as _pathlib
_PKG_ROOT = str(_pathlib.Path(__file__).resolve().parents[1])
if _PKG_ROOT not in _sys.path:
    _sys.path.insert(0, _PKG_ROOT)

from Modules.Stream import Module

module = Module("anime_cutout")
module.log_write("module loaded")

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ROOT = PROJECT_ROOT / "data" / "recordings"


def latest_frames_dir() -> Path | None:
    candidates = [p for p in DEFAULT_ROOT.glob("*/frames") if p.is_dir()]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def select_component(
    mask: np.ndarray,
    threshold: int,
    prefer_box=None,
):
    """选择主体连通区域。

    给了 prefer_box 时优先选与该区域重叠最多的连通块,避免把画面里
    另一个更大的角色当成主体;否则退回最大连通区域。
    """
    binary = mask > threshold
    if not binary.any():
        return None, 0

    labels, count = ndimage.label(binary)
    if count == 0:
        return None, 0

    sizes = ndimage.sum(binary, labels, range(1, count + 1))
    index = int(np.argmax(sizes)) + 1

    if prefer_box is not None:
        x0, y0, x1, y1 = prefer_box
        x0 = max(0, x0)
        y0 = max(0, y0)
        x1 = min(labels.shape[1] - 1, x1)
        y1 = min(labels.shape[0] - 1, y1)
        if x1 >= x0 and y1 >= y0:
            region = labels[y0 : y1 + 1, x0 : x1 + 1]
            values = region[region > 0]
            if values.size:
                overlap = np.bincount(values, minlength=count + 1)
                overlap[0] = 0
                best = int(np.argmax(overlap))
                if overlap[best] > 0:
                    index = best

    component = labels == index
    return component, int(component.sum())


def clean_edge_background(
    component: np.ndarray,
    image: Image.Image,
    tolerance: float = 25.0,
    band: int = 4,
):
    """用轮廓外的背景色清理边缘,保留角色内部的深色描边。

    只处理离边界 band 像素以内的区域:颜色接近背景的像素才删除。
    这样不会像旧逻辑那样把黑色描边、阴影等内部细节挖成透明洞。
    """
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
    ring = ndimage.binary_dilation(component, iterations=band + 6) & ~component
    if not ring.any():
        return component

    background = np.median(rgb[ring], axis=0)
    distance = np.sqrt(((rgb - background) ** 2).sum(axis=2))
    edge = component & ~ndimage.binary_erosion(
        component, iterations=band, border_value=0
    )
    return component & ~(edge & (distance < tolerance))


def extract_component(
    image: Image.Image,
    session,
    mask_threshold: int,
    min_area: int,
    clean_bg: bool,
    prefer_box=None,
    exclude_boxes=None,
):
    """提取主体,返回 (布尔 mask, 面积, 原图尺寸)。"""
    mask_img = remove(image.convert("RGB"), session=session, only_mask=True)
    mask = np.asarray(mask_img)

    if exclude_boxes:
        mask = mask.copy()
        for x0, y0, x1, y1 in exclude_boxes:
            x0 = max(0, x0)
            y0 = max(0, y0)
            x1 = min(mask.shape[1], x1)
            y1 = min(mask.shape[0], y1)
            mask[y0:y1, x0:x1] = 0

    component, area = select_component(mask, mask_threshold, prefer_box)
    if component is None or area < min_area:
        return None, 0, mask.shape

    if clean_bg:
        component = clean_edge_background(component, image)
        area = int(component.sum())
        if area < min_area:
            return None, 0, mask.shape

    return component, area, mask.shape


def component_bbox(component: np.ndarray, margin: int):
    """返回以主体中心为中心、四周扩展 margin 的裁剪框。"""
    ys, xs = np.where(component)
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    half_w = (x1 - x0) // 2 + margin
    half_h = (y1 - y0) // 2 + margin
    return cx - half_w, cy - half_h, cx + half_w, cy + half_h


def cutout_frame(
    image: Image.Image,
    session,
    mask_threshold: int,
    feather: float,
    padding: int,
    min_area: int,
    clean_bg: bool,
    fixed_box=None,
    exclude_boxes=None,
):
    component, area, shape = extract_component(
        image,
        session,
        mask_threshold,
        min_area,
        clean_bg,
        fixed_box,
        exclude_boxes,
    )
    if component is None:
        return None, area

    # 只保留二值主体,再做很窄的羽化;内部弱置信度区域会被扣掉
    if feather > 0:
        alpha = gaussian_filter(component.astype(np.float32), sigma=feather)
        alpha = np.clip((alpha - 0.15) / 0.7, 0.0, 1.0) * 255.0
    else:
        alpha = component.astype(np.float32) * 255.0
    alpha = alpha.astype(np.uint8)

    if fixed_box is not None:
        # 所有帧使用同一个裁剪框,人物位置不会抖动
        x0, y0, x1, y1 = fixed_box
    else:
        ys, xs = np.where(component)
        x0 = int(xs.min()) - padding
        y0 = int(ys.min()) - padding
        x1 = int(xs.max()) + padding
        y1 = int(ys.max()) + padding

    x0 = max(0, x0)
    y0 = max(0, y0)
    x1 = min(shape[1] - 1, x1)
    y1 = min(shape[0] - 1, y1)

    rgb = np.asarray(image.convert("RGB"))
    rgba = np.dstack([rgb, alpha])
    cropped = Image.fromarray(rgba[y0 : y1 + 1, x0 : x1 + 1], mode="RGBA")
    return cropped, area


def parse_exclude(value: str):
    """解析 x0,y0,x1,y1 排除区域(用来去掉游戏 UI)。"""
    parts = value.replace("，", ",").split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("格式应为 x0,y0,x1,y1")
    try:
        return tuple(int(float(p)) for p in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("坐标必须是数字") from exc


def main():
    parser = argparse.ArgumentParser(description="批量抠动漫人物")
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--model", type=str, default="u2netp")
    parser.add_argument("--mask-threshold", type=int, default=100)
    parser.add_argument("--feather", type=float, default=1.0)
    parser.add_argument("--clean-bg", dest="clean_bg", action="store_true", default=True)
    parser.add_argument("--no-clean-bg", dest="clean_bg", action="store_false")
    parser.add_argument("--padding", type=int, default=4)
    parser.add_argument("--stable", dest="stable", action="store_true", default=True)
    parser.add_argument("--no-stable", dest="stable", action="store_false")
    parser.add_argument("--stable-margin", type=int, default=12)
    parser.add_argument("--min-area", type=int, default=2000)
    parser.add_argument(
        "--exclude",
        action="append",
        type=parse_exclude,
        default=[],
        help="排除区域 x0,y0,x1,y1,可重复,用于去掉游戏 UI",
    )
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--skip-existing", action="store_true")
    args = parser.parse_args()

    input_dir = args.input or latest_frames_dir()
    if input_dir is None or not input_dir.is_dir():
        print("找不到输入目录,请用 --input 指定")
        return

    output_dir = args.output or (input_dir.parent / "cutout_anime")
    output_dir.mkdir(parents=True, exist_ok=True)

    files = sorted(input_dir.glob("*.png"))
    if args.limit > 0:
        files = files[: args.limit]

    print(f"输入: {input_dir}")
    print(f"输出: {output_dir}")
    print(f"模型: {args.model} | 图片数量: {len(files)}")
    if args.exclude:
        print(f"排除区域: {args.exclude}")

    session = new_session(args.model)

    # 用第一帧确定一个固定裁剪框,避免每帧 bbox 变化造成抖动
    fixed_box = None
    if args.stable and files:
        with Image.open(files[0]) as first:
            component, area, shape = extract_component(
                first,
                session,
                args.mask_threshold,
                args.min_area,
                args.clean_bg,
                exclude_boxes=args.exclude,
            )
        if component is not None:
            base = component_bbox(component, 0)
            base_w = base[2] - base[0]
            base_h = base[3] - base[1]
            margin = max(args.stable_margin, int(max(base_w, base_h) * 0.05))
            fixed_box = component_bbox(component, margin)
            print(
                f"固定裁剪框: {fixed_box} | "
                f"输出尺寸≈{fixed_box[2] - fixed_box[0]}x{fixed_box[3] - fixed_box[1]}"
            )

    done = 0
    skipped = 0
    failed = 0
    started = time.perf_counter()

    for i, path in enumerate(files, 1):
        out_path = output_dir / path.name
        if args.skip_existing and out_path.exists():
            continue

        try:
            with Image.open(path) as img:
                result, area = cutout_frame(
                    img,
                    session,
                    args.mask_threshold,
                    args.feather,
                    args.padding,
                    args.min_area,
                    args.clean_bg,
                    fixed_box,
                    args.exclude,
                )

            if result is None:
                skipped += 1
                print(f"[跳过] {path.name}: 主体面积={area}")
                continue

            result.save(out_path, optimize=False)
            done += 1

            if i <= 3:
                print(
                    f"[示例] {path.name}: 主体面积={area} 输出尺寸={result.size} "
                    f"耗时={time.perf_counter() - started:.1f}s"
                )
        except Exception as e:
            failed += 1
            print(f"[失败] {path.name}: {e}")

        if i % 50 == 0:
            elapsed = time.perf_counter() - started
            print(f"进度 {i}/{len(files)} | 已用时 {elapsed:.1f}s")

    print(f"完成: 成功 {done} 张,跳过 {skipped} 张,失败 {failed} 张")


if __name__ == "__main__":
    main()
