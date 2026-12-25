"""Agent工具通用模块"""
import ollama
import openai

from Modules.ManualError import ModelCallError
from Modules.Stream import Module, Config

config = Config()
module = Module("General")
module.log_write("通用工具模块加载")


def call_ollama(prompt):
    """历史摘要等后台生成:优先摘要模型,未配置则跟随主对话模型。

    摘要模型支持 ollama 服务 / 内置 llama-server / 远程 API 三种引擎。
    """
    sm = getattr(config, "summary_model", None) or {}
    name = (sm.get("name") or "").strip()
    if not name:
        # 跟随主对话模型
        am = config.agent_model
        name = am["name"]
        sm = {"engine": am.get("engine", "ollama" if am.get("local", True) else "remote"),
              "url": am.get("url", ""), "api_key": am.get("api_key", "")}
        if am.get("local", True) and not am.get("engine"):
            sm["engine"] = "ollama"
    engine = sm.get("engine") or ("ollama" if sm.get("local", True) else "remote")
    module.log_write(f"调用生成文本(摘要模型 {name}, 引擎 {engine})")
    try:
        if engine == "llama":
            from Services.llama_server import get_manager
            mgr = get_manager()
            base = mgr.ensure("summary", mgr.resolve_gguf(name) or name)
            client = openai.OpenAI(api_key="none", base_url=base,
                                   timeout=300, max_retries=0)
            resp = client.chat.completions.create(
                model=name, messages=[{"role": "user", "content": prompt}]
            )
            return resp.choices[0].message.content or ""
        if engine == "remote":
            client = openai.OpenAI(
                api_key=sm.get("api_key") or "none",
                base_url=sm.get("url") or "",
                timeout=180, max_retries=0,
            )
            resp = client.chat.completions.create(
                model=name, messages=[{"role": "user", "content": prompt}]
            )
            return resp.choices[0].message.content or ""
        # ollama 原生接口(保留 keep_alive 透传)
        client = ollama.Client(timeout=180)
        res = client.generate(model=name, prompt=prompt, stream=False)
    except Exception as e:
        module.log_write(f"Ollama 调用失败: {e}")
        raise
    return res["response"]
