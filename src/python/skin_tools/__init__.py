"""皮肤流水线工具集。

从游戏素材制作桌宠序列帧的完整流程,均为独立命令行脚本:
1. record_tool / screenshot_tool  录制或截图取原始帧
2. anime_cutout / cutout_tool     抠图去背景
3. align_frames                   帧间对齐
4. find_similar                   相似帧去重
5. make_sprite / make_animation   导出序列帧与动画

在项目根目录运行,例如:
    python src\\python\\skin_tools\\make_sprite.py --help
"""
