"""命令行壳:bundle 解析逻辑在 Services/ark_bundle.py。

用法(项目根目录):
    python scripts/ab_extract.py <输入.ab> <输出目录>
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "python"))

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        raise SystemExit(1)
    from Services.ark_bundle import extract_spine_groups

    groups = extract_spine_groups(sys.argv[1])
    out = sys.argv[2]
    os.makedirs(out, exist_ok=True)
    for stem, g in groups.items():
        with open(os.path.join(out, stem + ".skel"), "wb") as f:
            f.write(g["skel"])
        with open(os.path.join(out, stem + ".atlas"), "w", encoding="utf-8") as f:
            f.write(g["atlas"])
        for page, png in g["pages"].items():
            with open(os.path.join(out, page), "wb") as f:
                f.write(png)
        print("组:", stem, list(g["pages"]))
