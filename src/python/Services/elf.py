"""角色状态与实例"""
from enum import Enum
import random
import math

from PySide6.QtWidgets import QApplication

from Modules.Stream import Config, Module

module = Module("Elf")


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
        if not hasattr(self, "_module_logged"):
            self._module_logged = True
            module.log_write(f"初始化角色 {self.name} size={self.width}x{self.height}")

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
        module.log_write(f"刷新角色配置 {self.name} size={self.width}x{self.height}")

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

        # 只在水平方向 ±30° 内选目标，走路更平缓。
        x0, y0 = self.location
        angle = math.radians(random.uniform(-30, 30))
        direction = random.choice((-1, 1))
        distance = random.randint(200, 1200)

        # 先按屏幕边界缩短距离，避免夹取后角度被拉成陡坡。
        vx = direction * math.cos(angle)
        vy = math.sin(angle)
        allowed = 0
        for _ in range(2):
            max_dx = max_x - x0 if vx > 0 else -x0
            max_dy = max_y - y0 if vy > 0 else -y0
            limits = []
            if abs(vx) > 1e-6:
                limits.append(max_dx / vx)
            if abs(vy) > 1e-6:
                limits.append(max_dy / vy)
            allowed = min(limits) if limits else 0
            if allowed >= 40:
                break
            direction = -direction
            vx = direction * math.cos(angle)

        distance = min(distance, max(0, int(allowed) - 20))
        x = x0 + int(distance * vx)
        y = y0 + int(distance * vy)
        self.location = [
            min(max(0, x), max_x),
            min(max(0, y), max_y),
        ]