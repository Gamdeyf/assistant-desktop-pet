"""皮肤流水线工具集。

从游戏资源提取皮肤模型并制作桌宠序列帧:
1. 用提取工具从游戏包体扒出 Spine 模型(.atlas/.skel/贴图),放入 data/game_assets/
2. 渲染动画帧后:find_similar 找相似帧、align_frames 帧间对齐
3. make_sprite 导出透明序列帧、make_animation 合成循环预览

在项目根目录运行,例如:
    python src\\python\\skin_tools\\make_sprite.py --help
"""
