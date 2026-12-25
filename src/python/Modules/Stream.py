import os
import json
import sys
import time
from pathlib import Path
from typing import Literal

from Modules.ManualError import ConfigError, FileNotFound, ModelError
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
            # engine: "ollama" | "llama"(内置 llama-server) | "remote"
            "engine": "llama",
            "local": True,
            "url": "",
            "api_key": "",
            # 内置引擎时填 data/models 下的 GGUF 文件名
            "name": "bge-base-zh-v1.5-q8_0.gguf",
        }
        self.agent_model = {
            "engine": "ollama",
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
        # 高级模式:展开历史摘要/记忆嵌入等各环节模型单独配置
        self.advanced_models = False
        # 历史摘要模型,name 留空表示跟随主对话模型
        self.summary_model = {
            "engine": "ollama",
            "local": True,
            "url": "",
            "api_key": "",
            "name": "",
        }
        self.stream = True
        self.window = {"x_ratio": 0.1, "y_ratio": 0.1, "size": 200}
        self.window_layer = "top"
        self.reasoning_effort: ReasoningEffort = "low"
        self.extra_body = {"thinking": {"type": "enabled"}}

        # 桌宠行为:走动开关/速度、状态切换间隔与权重、当前皮肤、闲置入睡
        self.pet = {
            "walk_enabled": True,
            "walk_speed": 2,          # 每 20ms 移动像素数,越小越慢
            "status_interval": 3,     # 随机状态轮询秒数
            "idle_weight": 3,         # 待机/走路的相对权重
            "walk_weight": 2,
            "sleep_after_s": 300,     # 无操作多少秒后入睡,0 为不睡
            "skin": "boc4",           # sprites 目录下的皮肤键
            "auto_name": True,        # 名字跟随皮肤角色;False 用手动输入
        }
        # 回复气泡:形状样式、停留时长与外观
        self.bubble = {
            "style": "oval",          # oval 椭圆尾泡 / spiky 尖角喊话 / thought 思想泡
            "stream_hide_s": 10,      # 流式结束后停留秒数
            "reply_hide_s": 30,       # 非流式结束后停留秒数
            "bg_color": "#1c1c2a",
            "bg_alpha": 235,          # 0-255
            "border_color": "#89b4fa",
            "font_size": 0,           # px,0 表示跟随样式表
        }
        # 对话行为:历史压缩、工具轮数、Ollama 模型驻留
        self.chat = {
            "summary_trigger": 20,    # 历史超过多少条触发压缩
            "history_keep": 6,        # 压缩时保留最近多少条原文
            "max_tool_rounds": 8,
            "keep_alive": "",         # ollama 驻留时间,空=默认;如 "0"/"30m"/"-1"
            "request_timeout": 180,   # 单次模型请求超时(秒),防止大模型
                                      # 加载卡死导致输入框长时间禁用
        }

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
        for k in keys:
            if k in configs:
                setattr(self, k, configs[k])
            else:
                # 新版本新增的配置项:保留默认值并回写补齐,不影响启动
                module.log_write(f"配置缺少键 {k},使用默认值")
        try:
            self.save()
        except ConfigError:
            pass
        # 数值健全性兜底:窗口尺寸非法(0/负数)会让布局塌缩
        try:
            if int(self.window.get("size", 420)) <= 0:
                module.log_write("window.size 非法,重置为 420")
                self.window["size"] = 420
                self.save()
        except (TypeError, ValueError):
            self.window["size"] = 420
            self.save()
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
            # 简单轮转:超过 2MB 归档为 log.txt.1(覆盖旧档),防止无限膨胀
            try:
                if os.path.getsize(path) > 2 * 1024 * 1024:
                    os.replace(path, path + ".1")
            except OSError:
                pass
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
