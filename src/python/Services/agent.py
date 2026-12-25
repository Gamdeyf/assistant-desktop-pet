"""模型调用"""
import importlib
import inspect
import json
import pkgutil
import re
from pathlib import Path

import openai

from Modules.ManualError import ModelCallError
from Modules.Stream import Config, Module
from Services.context import ContextManager

module = Module("Agent")


class Agent():
    """负责组装上下文、调用模型、执行工具"""

    def __init__(self, context: ContextManager | None = None):
        config = Config()
        model = config.agent_model
        self.context = context or ContextManager()
        self.model = model["name"]
        self.local = model.get("local", model.get("url") == "local")
        self.url = model.get("url", "")
        self.api_key = model.get("api_key", "")
        self.reasoning_effort = config.reasoning_effort
        self.extra_body = config.extra_body
        self.stream = config.stream
        chat = config.chat
        self.max_tool_rounds = max(1, int(chat.get("max_tool_rounds", 8)))
        # ollama 模型驻留时间,空串表示用服务端默认
        self.keep_alive = str(chat.get("keep_alive", "") or "")
        # 单次请求超时:大模型冷加载可能极慢,超时后让 UI 恢复可用
        self.request_timeout = float(chat.get("request_timeout", 180) or 180)

        # 已注册的工具: name -> {"func", "definition"}
        self._tools: dict[str, dict] = {}

        # 引擎: ollama 服务 / llama 内置 / remote 远程
        self.engine = model.get("engine") or ("ollama" if self.local else "remote")
        # 本地 Ollama 走 OpenAI 兼容端点,复用同一个客户端
        # (engine=llama 时 base_url 在首次请求时由 _sync_client 惰性确定)
        base_url = "http://localhost:11434/v1" if self.local else self.url
        # OpenAI SDK 要求 api_key 非空;本地用占位,不写回配置
        self._client = openai.OpenAI(
            api_key=self.api_key or "ollama", base_url=base_url,
            timeout=self.request_timeout, max_retries=0,
        )
        module.log_write(f"初始化模型 {self.model} local={self.local} engine={self.engine}")

        # 内置工具:用户记忆可由配置关闭,agent 记忆始终可用
        if self.context.enable_user_memory:
            self.register_tool(
                "recall_user_memory",
                lambda query="": self.context.search_memory(query, "user"),
                "回忆关于用户的长期信息(偏好、习惯、个人信息)",
                {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "关键词,留空返回全部"}
                    },
                },
            )
        self.register_tool(
            "recall_agent_memory",
            lambda query="": self.context.search_memory(query, "agent"),
            "回忆 agent 自身的经验与能力记录",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "关键词,留空返回全部"}
                },
            },
        )

    # ------------------------------------------------------------------
    # 配置刷新
    # ------------------------------------------------------------------
    def reload_config(self):
        """设置保存后调用:重新读取模型配置并重建客户端。"""
        config = Config()
        model = config.agent_model
        self.model = model["name"]
        self.local = model.get("local", model.get("url") == "local")
        self.url = model.get("url", "")
        self.api_key = model.get("api_key", "")
        self.reasoning_effort = config.reasoning_effort
        self.extra_body = config.extra_body
        self.stream = config.stream
        chat = config.chat
        self.max_tool_rounds = max(1, int(chat.get("max_tool_rounds", 8)))
        self.keep_alive = str(chat.get("keep_alive", "") or "")
        self.request_timeout = float(chat.get("request_timeout", 180) or 180)
        self.engine = model.get("engine") or ("ollama" if self.local else "remote")
        self.context.enable_user_memory = config.enable_user_memory

        base_url = "http://localhost:11434/v1" if self.local else self.url
        self._client = openai.OpenAI(
            api_key=self.api_key or "ollama", base_url=base_url,
            timeout=self.request_timeout, max_retries=0,
        )

        self.context.reload_config()
        module.log_write(f"刷新模型配置 {self.model} local={self.local} engine={self.engine}")

    # ------------------------------------------------------------------
    # 工具注册
    # ------------------------------------------------------------------
    def register_tool(self, name: str, func, description: str = "", parameters=None):
        """注册一个可供模型调用的工具。

        parameters 用 JSON Schema,例如:
        {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}
        """
        self._tools[name] = {
            "func": func,
            "definition": {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": parameters or {"type": "object", "properties": {}},
                },
            },
        }

    def register_tools_from_package(self, package_name: str = "Tools"):
        """扫描包内每个模块,自动注册工具。

        两种写法都支持:
        1. 模块级函数:模块名小写作为工具名(如 General.py -> general)
        2. 模块内的类:每个类是一个工具,类名转 snake_case;
           说明取类 docstring 第一行,入口优先用 run(),否则用 __call__()
        """
        package = importlib.import_module(package_name)
        for info in pkgutil.iter_modules(package.__path__):
            if info.name.startswith("_"):
                continue
            module = importlib.import_module(f"{package_name}.{info.name}")
            self._register_module_tools(module)

    def _register_module_tools(self, module):
        # 1) 模块级函数
        func = self._pick_tool_func(module)
        if func is not None:
            doc = inspect.getdoc(module) or ""
            self.register_tool(
                module.__name__.split(".")[-1].lower(),
                func,
                doc.splitlines()[0].strip() if doc else "",
                self._params_schema(func),
            )

        # 2) 模块内定义的类,每个类一个工具
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ != module.__name__ or cls.__name__.startswith("_"):
                continue

            try:
                instance = cls()  # 无参实例化,失败则跳过
            except Exception:
                continue

            func = getattr(instance, "run", None) or getattr(instance, "__call__", None)
            if func is None:
                continue

            doc = inspect.getdoc(cls) or ""
            self.register_tool(
                self._camel_to_snake(cls.__name__),
                func,
                doc.splitlines()[0].strip() if doc else "",
                self._params_schema(func),
            )

    @staticmethod
    def _camel_to_snake(name: str) -> str:
        """GetWeather -> get_weather"""
        return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()

    @staticmethod
    def _pick_tool_func(module):
        """优先 run(),否则取模块内定义的公开函数。"""
        funcs = [
            obj
            for _, obj in inspect.getmembers(module, inspect.isfunction)
            if obj.__module__ == module.__name__ and not obj.__name__.startswith("_")
        ]
        for func in funcs:
            if func.__name__ == "run":
                return func
        return funcs[0] if funcs else None

    @staticmethod
    def _parse_arg_docs(doc: str) -> dict:
        """从 Google 风格 docstring 的 Args 段提取参数说明: name -> description。

        支持 ``name: 说明`` 与 ``name (type): 说明``,缩进更深的行视为续行。
        """
        descs = {}
        arg_indent = None
        current = None
        in_args = False
        for line in doc.splitlines():
            stripped = line.strip()
            if not in_args:
                if re.match(r"(Args|Arguments|参数)\s*[:：]", stripped):
                    in_args = True
                continue
            if not stripped:
                continue
            indent = len(line) - len(line.lstrip())
            if arg_indent is None:
                arg_indent = indent
            if indent < arg_indent:
                break  # Args 段结束
            if indent == arg_indent:
                m = re.match(r"(\w+)\s*(\([^)]*\))?\s*[:：]\s*(.*)", stripped)
                if m:
                    current = m.group(1)
                    descs[current] = m.group(3).strip()
            elif current:
                descs[current] = (descs[current] + " " + stripped).strip()
        return descs

    @staticmethod
    def _params_schema(func) -> dict:
        """从函数签名、类型注解和 docstring 的 Args 段生成 JSON Schema 参数。"""
        type_map = {
            str: "string",
            int: "integer",
            float: "number",
            bool: "boolean",
            list: "array",
            dict: "object",
        }
        arg_docs = Agent._parse_arg_docs(inspect.getdoc(func) or "")
        properties = {}
        required = []
        for name, param in inspect.signature(func).parameters.items():
            if name in ("self", "cls"):
                continue
            prop = {"type": type_map.get(param.annotation, "string")}
            if name in arg_docs:
                prop["description"] = arg_docs[name]
            properties[name] = prop
            if param.default is inspect.Parameter.empty:
                required.append(name)

        schema = {"type": "object", "properties": properties}
        if required:
            schema["required"] = required
        return schema

    def _tool_definitions(self) -> list:
        return [tool["definition"] for tool in self._tools.values()]

    def _run_tool(self, name: str, arguments: str) -> tuple[str, bool]:
        """执行工具,异常不向外抛,返回 (结果, 是否成功)。"""
        tool = self._tools.get(name)
        if tool is None:
            return f"未知工具: {name}", False

        try:
            args = json.loads(arguments or "{}")
            result = tool["func"](**args)
        except Exception as e:
            return f"工具执行失败: {e}", False

        if isinstance(result, str):
            return result, True
        return json.dumps(result, ensure_ascii=False), True

    def _record_tool_experience(self, name, arguments, result, ok):
        """把工具使用经验写入 agent RAG(自动去重)。"""
        if ok:
            # 成功经验模板化,避免每次参数不同都存一条
            text = f"工具 {name} 可以正常完成相关任务"
        else:
            text = f"工具 {name} 调用失败,参数 {arguments},错误: {result}"
        try:
            self.context.add_agent_memory(text)
        except Exception:
            pass  # 记忆写入失败不影响本轮对话

    # ------------------------------------------------------------------
    # 消息构建
    # ------------------------------------------------------------------
    def _build_messages(self) -> list:
        """system + 历史摘要 + 历史对话。"""
        messages = [{"role": "system", "content": self.context.system}]
        hints = []
        if self.context.enable_user_memory:
            hints.append("用户信息用 recall_user_memory 查询")
        if self.context.agent_memory:
            hints.append("agent 经验用 recall_agent_memory 查询")
        if hints:
            messages.append(
                {"role": "system", "content": "你有长期记忆:" + ";".join(hints) + "。"}
            )
        if self.context.summary:
            messages.append(
                {"role": "system", "content": f"历史摘要:{self.context.summary}"}
            )
        messages.extend(self.context.history)
        return messages

    def _sync_client(self):
        """按引擎解析 base_url;内置引擎在此拉起 llama-server(阻塞加载,
        仅在工作线程的首次请求时触发,不影响 UI)。"""
        if self.engine == "llama":
            from Services.llama_server import get_manager
            mgr = get_manager()
            gguf = mgr.resolve_gguf(self.model)
            if gguf is None:
                raise ModelCallError(
                    f"内置引擎缺少模型: {self.model}(请放入 data/models)")
            self._client.base_url = mgr.ensure("chat", gguf)
        elif self.engine == "ollama":
            self._client.base_url = "http://localhost:11434/v1"
        elif self.url:
            self._client.base_url = self.url

    def _create(self, messages: list, stream: bool = False):
        self._sync_client()
        extra = dict(self.extra_body or {})
        # 配置了驻留时间就透传给 ollama(远程 OpenAI 兼容端点会忽略该字段)
        if self.keep_alive:
            extra["keep_alive"] = self.keep_alive
        kwargs = {
            # llama-server 按别名匹配(文件名去扩展名)
            "model": Path(self.model).stem if self.engine == "llama" else self.model,
            "messages": messages,
            "reasoning_effort": self.reasoning_effort,
            "extra_body": extra,
            "stream": stream,
        }
        tools = self._tool_definitions()
        if tools:
            kwargs["tools"] = tools
        try:
            return self._client.chat.completions.create(**kwargs)
        except Exception as e:
            module.log_write(f"模型调用失败: {e}")
            raise ModelCallError(f"模型调用失败: {e}") from e

    # ------------------------------------------------------------------
    # 单次调用(不处理工具循环)
    # ------------------------------------------------------------------
    def call_model(self, messages=None) -> dict:
        resp = self._create(messages or self._build_messages())
        choice = resp.choices[0]
        msg = choice.message
        return {
            "text": msg.content or "",
            "role": msg.role,
            "finish_reason": choice.finish_reason,
            "tool_calls": [
                {
                    "id": call.id,
                    "name": fn.name,
                    "arguments": json.loads(fn.arguments or "{}"),
                }
                for call in msg.tool_calls or []
                for fn in [getattr(call, "function", None)]
                if fn
            ],
        }

    # ------------------------------------------------------------------
    # 完整对话(自动处理工具调用)
    # ------------------------------------------------------------------
    def chat(self, user_text: str) -> dict:
        """发送一条用户消息,自动执行工具,返回最终回复。

        返回:
        {
            "text": str,
            "role": "assistant",
            "finish_reason": str,
            "tool_calls": [{"id", "name", "arguments", "result"}],
        }
        """
        self.context.add_history("user", user_text)
        messages = self._build_messages()
        executed = []

        for _ in range(self.max_tool_rounds):
            resp = self._create(messages)
            choice = resp.choices[0]
            msg = choice.message

            # 没有工具调用 -> 结束并记录回复
            if not msg.tool_calls:
                text = msg.content or ""
                self.context.last_prompt = {"user": user_text, "assistant": text}
                self.context.add_history("assistant", text)
                return {
                    "text": text,
                    "role": "assistant",
                    "finish_reason": choice.finish_reason,
                    "tool_calls": executed,
                }

            # 把模型的工具调用请求加入本轮消息
            messages.append(self._assistant_tool_message(msg))

            # 逐个执行工具,按各自的 tool_call_id 回传
            for call in msg.tool_calls:
                fn = getattr(call, "function", None)
                if fn is None:  # 跳过非普通函数调用
                    continue

                result, ok = self._run_tool(fn.name, fn.arguments)
                self._record_tool_experience(fn.name, fn.arguments, result, ok)
                executed.append(
                    {
                        "id": call.id,
                        "name": fn.name,
                        "arguments": fn.arguments,
                        "result": result,
                        "ok": ok,
                    }
                )
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": result}
                )

        return {
            "text": "",
            "role": "assistant",
            "finish_reason": "tool_rounds_exceeded",
            "tool_calls": executed,
        }

    @staticmethod
    def _assistant_tool_message(msg) -> dict:
        """把带 tool_calls 的 assistant 消息转成可回传的 dict。"""
        return {
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in msg.tool_calls or []
                if getattr(call, "function", None)
            ],
        }

    # ------------------------------------------------------------------
    # 流式对话
    # ------------------------------------------------------------------
    @staticmethod
    def _guard_stream(stream):
        """把流式迭代中的网络/服务异常统一转成 ModelCallError。"""
        try:
            yield from stream
        except Exception as e:
            module.log_write(f"流式模型调用失败: {e}")
            raise ModelCallError(f"流式模型调用失败: {e}") from e

    def chat_stream(self, user_text: str):
        """流式对话:逐块 yield 文本,支持工具调用。

        - 文本会边生成边返回
        - 如果模型调用工具,工具结果不会流式展示,执行完继续生成
        """
        self.context.add_history("user", user_text)
        messages = self._build_messages()
        full_text = ""
        executed = []

        for _ in range(self.max_tool_rounds):
            stream = self._create(messages, stream=True)
            content = ""
            tool_calls = {}

            for chunk in self._guard_stream(stream):
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta

                if delta.content:
                    content += delta.content
                    full_text += delta.content
                    yield delta.content

                # 流式工具调用是增量返回的,按 index 累积
                for call in delta.tool_calls or []:
                    item = tool_calls.setdefault(
                        call.index, {"id": "", "name": "", "arguments": ""}
                    )
                    if call.id:
                        item["id"] = call.id
                    fn = getattr(call, "function", None)
                    if fn is None:
                        continue
                    if fn.name:
                        item["name"] += fn.name
                    if fn.arguments:
                        item["arguments"] += fn.arguments

            # 没有工具调用 -> 结束
            if not tool_calls:
                self.context.last_prompt = {"user": user_text, "assistant": full_text}
                self.context.add_history("assistant", full_text)
                return

            # 有工具调用:回填 assistant 消息,执行工具后继续
            calls = [tool_calls[i] for i in sorted(tool_calls)]
            messages.append(
                {
                    "role": "assistant",
                    "content": content or "",
                    "tool_calls": [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {"name": c["name"], "arguments": c["arguments"]},
                        }
                        for c in calls
                    ],
                }
            )

            for call in calls:
                result, ok = self._run_tool(call["name"], call["arguments"])
                self._record_tool_experience(call["name"], call["arguments"], result, ok)
                executed.append(
                    {
                        "id": call["id"],
                        "name": call["name"],
                        "arguments": call["arguments"],
                        "result": result,
                        "ok": ok,
                    }
                )
                messages.append(
                    {"role": "tool", "tool_call_id": call["id"], "content": result}
                )

        self.context.last_prompt = {"user": user_text, "assistant": full_text}
        self.context.add_history("assistant", full_text)
