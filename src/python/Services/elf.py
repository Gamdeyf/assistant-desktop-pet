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

    # 各模式推荐的窗口宽度范围(px)与默认值,设置窗口据此夹取滑块
    MODE_RANGES = {"small": (60, 160), "medium": (160, 320), "large": (300, 800)}
    MODE_DEFAULTS = {"small": 100, "medium": 220, "large": 400}

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        config = Config()
        self.name = config.elf_name
        self.width = config.window["size"]
        # 模式优先取配置,缺省按宽度推断(兼容旧配置)
        self.mode = config.window.get("mode") or self.infer_mode(self.width)
        self.height = 0
        self.get_height()
        self.status = Status.Idle
        self.location = [1, 1]
        # 每 20ms 移动的像素数，数值越小走路越慢。
        self.speed = 2
        self.status_duration = 0
        self._load_pet_config()
        if not hasattr(self, "_module_logged"):
            self._module_logged = True
            module.log_write(
                f"初始化角色 {self.name} 模式={self.mode} size={self.width}x{self.height}"
            )

    @staticmethod
    def infer_mode(width: int) -> str:
        """配置未显式指定模式时,按宽度推断小/中/大(兼容旧配置)。"""
        if width < 100:
            return "small"
        if width < 300:
            return "medium"
        return "large"

    @staticmethod
    def height_for(mode: str, width: int) -> int:
        """各模式对应的高度规则,与旧版阈值公式保持一致。"""
        if mode == "small":
            return int(1.35 * width)
        if mode == "medium":
            return int(width * 1.325 + 2.5)
        return width + 100

    def get_height(self) -> int:
        """根据当前模式与宽度计算高度,并返回高度。"""
        self.height = Elf.height_for(self.mode, self.width)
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
        """设置保存后重新读取名字、模式、窗口尺寸和行为参数。"""
        config = Config()
        self.name = config.elf_name
        self.width = config.window.get("size", 200)
        self.mode = config.window.get("mode") or self.infer_mode(self.width)
        self.get_height()
        self._load_pet_config()
        module.log_write(
            f"刷新角色配置 {self.name} 模式={self.mode} size={self.width}x{self.height}"
        )

    def _load_pet_config(self):
        """读取桌宠行为配置:走动开关、速度、状态权重。"""
        pet = Config().pet
        self.walk_enabled = bool(pet.get("walk_enabled", True))
        self.speed = max(1, int(pet.get("walk_speed", 2)))
        self.idle_weight = max(1, int(pet.get("idle_weight", 3)))
        self.sleep_weight = max(1, int(pet.get("sleep_weight", 5)))
        # 关闭走动后走路权重强制为 0
        self.walk_weight = max(0, int(pet.get("walk_weight", 2))) if self.walk_enabled else 0

    def random_status(self):
        """按配置的权重随机切换状态;Walking 时生成一个屏幕内的目标位置。"""
        duration = {Status.Idle: 10, Status.Sleeping: 50, Status.Walking: 5}
        candidates = [
            (Status.Idle, self.idle_weight),
            (Status.Sleeping, self.sleep_weight),
            (Status.Walking, self.walk_weight),
        ]
        candidates = [(s, w) for s, w in candidates if w > 0]

        self.status = random.choices(
            [s for s, _ in candidates], weights=[w for _, w in candidates]
        )[0]
        self.status_duration = duration[self.status]
        if self.status == Status.Walking:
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