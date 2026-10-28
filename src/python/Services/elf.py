"""角色状态与实例"""
from enum import Enum
import random
import math

from PySide6.QtWidgets import QApplication

from Modules.Stream import Config


class Status(Enum):
    Idle = 1
    Sleeping = 2
    Walking = 3


class Elf():
    """桌宠角色(单例)"""

    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        config = Config()
        self.name = config.elf_name
        self.width = config.window["size"]
        self.height = 0
        self.get_height()
        self.status = Status.Idle
        self.location = [1, 1]
        # 每 20ms 移动的像素数，数值越小走路越慢。
        self.speed = 2
        self.status_duration = 0

    def get_height(self) -> int:
        """根据宽度计算高度,并返回高度。"""
        if self.width < 100:
            self.height = int(1.35 * self.width)
        elif self.width < 300:
            self.height = int(self.width * 1.325 + 2.5)
        else:
            self.height = self.width + 100
        return self.height

    @property
    def size(self) -> list:
        """兼容旧代码:返回 [宽, 高]。"""
        return [self.width, self.height]

    def status_update(self, status: Status):
        self.status = status

    def reply(self, anser: str):
        pass

    def reload_config(self):
        """设置保存后重新读取名字和窗口尺寸。"""
        config = Config()
        self.name = config.elf_name
        self.width = config.window.get("size", 200)
        self.get_height()

    def random_status(self):
        """随机切换状态;Walking 时生成一个屏幕内的目标位置。"""
        idle = [1, 2, 3]
        sleep = [4, 5, 6, 7, 8]
        walk = [9, 10]

        if self.status == Status.Idle:
            s = random.randint(1, 10)
        elif self.status == Status.Walking:
            s = random.randint(4, 10)
        else:
            s = random.randint(1, 8)

        if s in idle:
            self.status = Status.Idle
            self.status_duration = 10
        elif s in sleep:
            self.status = Status.Sleeping
            self.status_duration = 50
        elif s in walk:
            self.status = Status.Walking
            self.status_duration = 5
            self._walk_step()

    def _walk_step(self):
        """随机方向走一段距离,并把目标限制在屏幕可用区域内。"""
        screen = QApplication.primaryScreen().availableGeometry()
        max_x = max(0, screen.width() - self.width)
        max_y = max(0, screen.height() - self.height)

        distance = random.randint(200, 1200)
        angle = random.uniform(0, 2 * math.pi)
        x = self.location[0] + int(distance * math.cos(angle))
        y = self.location[1] + int(distance * math.sin(angle))

        # 关键:夹在屏幕内,窗口不会跑出去
        self.location = [
            min(max(0, x), max_x),
            min(max(0, y), max_y),
        ]