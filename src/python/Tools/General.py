"""Agent工具通用模块"""
import ollama

from Modules.ManualError import ModelCallError
from Modules.Stream import Module, Config

config = Config()
module = Module("General")
module.log_write("通用工具模块加载")


def call_ollama(prompt):
    module.log_write("调用 Ollama 生成文本")
    try:
        client = ollama.Client(timeout=180)
        res = client.generate(model=config.agent_model["name"], prompt=prompt, stream=False)
    except Exception as e:
        module.log_write(f"Ollama 调用失败: {e}")
        raise
    return res["response"]
