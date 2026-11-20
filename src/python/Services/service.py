"""服务端模块聚合导出

外部继续用 `from Services.service import Elf, Agent` 即可;
具体实现拆在 elf.py / context.py / agent.py。
"""
from Modules.Stdio import stdio
from Modules.Stream import Module
from Services.agent import Agent
from Services.context import ContextManager
from Services.elf import Elf, Status

stdio()
module = Module("Services")
module.log_write("服务模块加载")

__all__ = ["Status", "Elf", "ContextManager", "Agent"]
