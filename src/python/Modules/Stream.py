import os
import json
import sys
import time
from pathlib import Path
from typing import Literal

from Modules.ManualError import ConfigError, FileNotFound, KeyLack, ModelError
from Modules.Stdio import stdio

stdio()

CONFIG_PATH = "config.json"

# 运行目录:源码运行时指向项目根目录;打包后指向 exe 所在目录。
# 这样 data、config.json 等资源不会依赖启动快捷方式的工作目录。
def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]

# 推理强度只能是这几个字面量,与 OpenAI SDK 的 ReasoningEffort 对齐
ReasoningEffort = Literal["none", "minimal", "low", "medium", "high"]


def current_time(fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """返回当前时间的字符串,默认格式如 2026-10-25 14:30:00。"""
    return time.strftime(fmt, time.localtime())


class Config():
    """存储配置文件，含初始配置"""
    _instance = None

    # 这两个路径由运行位置决定，不写入 config.json，避免拷贝后路径失效。
    RUNTIME_KEYS = {"data_path", "program_path"}

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if getattr(self, "_initialized", False):
            return
        self._initialized = True

        root = app_root()
        self.elf_name = "Skadi"

        self.data_path = str(root / "data")
        self.program_path = str(root)
        self.tool_instructions = "tools_instruction.txt"
        self.memory_path = "memory.txt"
        self.rag_db_path = "agent_rag.db"
        self.enable_user_memory = True

        self.rag_model = {
            "local": True,
            "url": "",
            "api_key": "",
            "name": "qwen3-embedding:0.6b",
        }
        self.agent_model = {
            "local": True,
            "url": "",
            "api_key": "",
            "name": "qwen3:14b",
            # 本地模型可配合云端模型:无法完成时向云端求助
            "cloud": {
                "enabled": False,
                "url": "",
                "api_key": "",
                "name": "",
            },
        }
        self.stream = True
        self.window = {"x_ratio": 0.1, "y_ratio": 0.1, "size": 200}
        self.window_layer = "top"
        self.reasoning_effort: ReasoningEffort = "low"
        self.extra_body = {"thinking": {"type": "enabled"}}

    # ----- 配置文件读写 -----
    def path(self) -> str:
        """当前配置文件路径。"""
        return os.path.join(self.data_path, CONFIG_PATH)

    def keys(self) -> list[str]:
        """所有可配置项(公开属性),不含运行时自动计算的路径。"""
        return [
            k
            for k in vars(self)
            if not k.startswith("_") and k not in self.RUNTIME_KEYS
        ]

    def save(self):
        """把当前配置写入文件(生成默认配置或保存修改)。"""
        try:
            os.makedirs(self.data_path, exist_ok=True)
            data = {k: getattr(self, k) for k in self.keys()}
            with open(self.path(), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
        except OSError as e:
            raise ConfigError(f"配置写入失败: {e}") from e

    def load(self) -> "Config":
        """从文件加载配置;文件不存在时先用当前默认值创建。"""
        if not os.path.exists(self.path()):
            self.save()

        try:
            with open(self.path(), encoding="utf-8") as f:
                configs = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            raise ConfigError(f"配置读取失败: {e}") from e

        keys = self.keys()
        missing = [k for k in keys if k not in configs]
        if missing:
            raise KeyLack(f"配置文件缺少键: {', '.join(missing)}")

        for k in keys:
            setattr(self, k, configs[k])
        return self


class Module():
    """模块类,各模块的调试输出依靠"""
    def __init__(self,name):
        self.name = name

    def log_write(self, content: str):
        """追加一条模块日志；日志目录不可写时静默跳过，不影响主流程。"""
        try:
            data_path = Config().data_path
            os.makedirs(data_path, exist_ok=True)
            path = os.path.join(data_path, "log.txt")
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"[{self.name}] [{current_time()}] {content}\n")
        except OSError:
            pass

    def dout(self, content):
        print(f"[{self.name}] [{current_time()}] {content}")


def json_load(file_name: str) -> dict:
    p = os.path.join(Config().data_path, file_name)
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def check_file():
    """检查文件完整性"""
    fs = [CONFIG_PATH]
    for f in fs:
        if not os.path.exists(os.path.join(Config().data_path, f)):
            raise FileNotFound(f"缺少文件{os.path.basename(f)}")

def load_config() -> Config:
    """加载配置(兼容入口,实际逻辑在 Config.load)。"""
    return Config().load()


module = Module("Stream")
module.log_write("Stream 模块加载")


def init():
    """程序初始化"""
    try:
        load_config()
        check_file()
    except ModelError as e:
        module.log_write(f"{e}")
        module.dout(e)
        exit()


if __name__ == "__main__":
    init()
