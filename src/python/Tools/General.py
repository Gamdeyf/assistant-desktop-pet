"""Agent工具通用模块"""
import ollama
from Modules.Stream import Module, Config

config = Config()
module = Module("tools")


def call_ollama(prompt):
    res = ollama.generate(model=config.agent_model["name"], prompt=prompt, stream=False)
    return res["response"]
