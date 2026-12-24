"""命令行壳:渲染逻辑在 Services/spine_render.py。

用法(项目根目录):
    python scripts/spine_render.py <skel/atlas 前缀> --list
    python scripts/spine_render.py <前缀> --out data/sprites/pet_idle_xxx --auto \
        [--walk-out data/sprites/pet_walk_xxx] [--fps 30] [--facing right]
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "python"))

from Services.spine_render import main

if __name__ == "__main__":
    main()
