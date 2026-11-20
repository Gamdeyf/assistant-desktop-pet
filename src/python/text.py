import io
import sys

import ollama

from Modules.Stream import Module

module = Module("text")
module.log_write("module loaded")

if isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout.reconfigure(encoding="utf-8")

res = ollama.chat(
    model="qwen2.5:14b-instruct",
    messages = [{"role": "user", "context": "test massage"}])

print(res["message"]["content"])