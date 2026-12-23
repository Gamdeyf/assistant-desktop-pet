"""上下文管理:历史、摘要、记忆

用户画像和 agent 经验都存进同一个向量库,用 scope 区分:
- user  : 用户偏好、习惯、个人信息
- agent : agent 的经验与能力记录
"""
import json
import os

from Modules.Stream import Config, Module
from Services.elf import Elf
from Services.rag import VectorStore
from Tools import General

module = Module("Context")


class ContextManager():
    """上下文管理"""

    HISTORY_FILE = "history.json"

    def __init__(self):
        elf = Elf()
        config = Config()
        self.model = config.rag_model["name"]
        self.data_path = config.data_path
        self.memory_path = config.memory_path  # 仅用于迁移旧的文本记忆
        self.enable_user_memory = config.enable_user_memory
        self.history_path = os.path.join(self.data_path, self.HISTORY_FILE)
        self.history: list[dict] = []
        self.summary = ""
        self.memory = ""
        self.agent_memory = ""
        self.rag = VectorStore(model=config.rag_model["name"])
        self.last_prompt = {}
        self.user = ""
        self.tool = ""
        self.tool_id = ""
        self.system = f"你的名字是{elf.name}，你是一个智能助手，你要回答用户的问题，利用工具完成用户的任务"
        self.load_history()
        self.load_memory()
        module.log_write(f"初始化上下文 history={len(self.history)} agent_memory={bool(self.agent_memory)}")

    # ------------------------------------------------------------------
    # 记忆
    # ------------------------------------------------------------------
    def reload_config(self):
        """设置保存后重新读取 RAG 模型、记忆开关和人设。"""
        config = Config()
        elf = Elf()
        self.model = config.rag_model["name"]
        self.enable_user_memory = config.enable_user_memory
        self.rag.model = config.rag_model["name"]
        self.system = f"你的名字是{elf.name}，你是一个智能助手，你要回答用户的问题，利用工具完成用户的任务"
        self.load_memory()

    def load_memory(self):
        """从向量库加载记忆;用户画像可由配置关闭。"""
        if self.enable_user_memory:
            self.memory = "\n".join(self.rag.all_texts("user"))
            # 一次性迁移:旧的 memory.txt -> user scope
            if not self.memory:
                old = self._read_text(self.memory_path)
                if old:
                    self.rag.add(old, "user")
                    self.memory = old
        else:
            self.memory = ""

        self.agent_memory = "\n".join(self.rag.all_texts("agent"))

    def _read_text(self, name: str) -> str:
        path = os.path.join(self.data_path, name)
        if not os.path.exists(path):
            return ""
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()

    def memory_add(self):
        """用模型整合旧画像与新信息,整体替换 user scope。"""
        if not self.enable_user_memory:
            return

        old = "\n".join(self.rag.all_texts("user"))
        new = (
            self.last_prompt
            if isinstance(self.last_prompt, str)
            else json.dumps(self.last_prompt, ensure_ascii=False)
        )
        prompt = f"""
        总结一下下列关于用户的信息、习惯等信息,将之前的信息与新信息整合,去除重复的,增加新的。
        之前的内容:
        {old}
        新内容:
        {new}
        """
        summary = General.call_ollama(prompt)
        self.rag.replace(summary, "user")
        self.memory = summary

    def add_agent_memory(self, content: str):
        """把一条 agent 经验向量化后存入 agent scope。"""
        text = content.strip()
        if not text:
            return
        if self.rag.add_unique(text, "agent"):
            self.agent_memory = (self.agent_memory + "\n" + text).strip()

    def search_memory(self, query: str = "", scope: str = "user") -> str:
        """按 scope 检索记忆,user 与 agent 都走向量检索。"""
        if scope == "user" and not self.enable_user_memory:
            return "用户画像记忆未开启"

        if not query:
            texts = self.rag.all_texts(scope)
            label = "用户" if scope == "user" else "agent"
            return "\n".join(texts) if texts else f"暂无{label}记忆"

        hits = self.rag.search(query, scope=scope, top_k=3)
        return "\n".join(hits) if hits else "没有找到相关记忆"

    # ------------------------------------------------------------------
    # 历史
    # ------------------------------------------------------------------
    def load_history(self):
        """从文件加载历史;文件不存在或损坏时从空开始。"""
        if not os.path.exists(self.history_path):
            return
        try:
            with open(self.history_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.summary = data.get("summary", "")
            self.history = data.get("history", [])
        except (OSError, json.JSONDecodeError) as e:
            module.log_write(f"读取历史失败: {e}")
            self.summary = ""
            self.history = []

    def save_history(self):
        """把摘要和历史写回文件。"""
        os.makedirs(self.data_path, exist_ok=True)
        with open(self.history_path, "w", encoding="utf-8") as f:
            json.dump(
                {"summary": self.summary, "history": self.history},
                f,
                ensure_ascii=False,
                indent=2,
            )

    def add_history(self, role: str, content: str):
        """追加一条对话并立即落盘;历史过长时自动总结并更新记忆。"""
        self.history.append({"role": role, "content": content})
        self.save_history()
        try:
            trigger = int(Config().chat.get("summary_trigger", 20))
        except (TypeError, ValueError):
            trigger = 20
        if len(self.history) > max(4, trigger):
            self.summery_history()
            self.memory_add()

    def summery_history(self, keep_recent: int | None = None):
        """把较早的历史压缩成摘要,保留最近若干条原文(条数来自配置)。"""
        if keep_recent is None:
            try:
                keep_recent = int(Config().chat.get("history_keep", 6))
            except (TypeError, ValueError):
                keep_recent = 6
        keep_recent = max(2, keep_recent)
        if len(self.history) <= keep_recent:
            return

        old = self.history[:-keep_recent]
        text = "\n".join(f"{m['role']}: {m['content']}" for m in old)
        prompt = f"""
        把下面的对话历史压缩成简洁摘要,保留关键事实、用户偏好和未完成事项,去掉寒暄和重复。
        已有摘要:
        {self.summary}
        本次历史:
        {text}
        """
        self.summary = General.call_ollama(prompt)
        self.history = self.history[-keep_recent:]
        self.save_history()
        module.log_write("已压缩历史摘要")

    def get_prompt(self):
        """返回最近一条 assistant 回复,作为上一轮输出。"""
        for msg in reversed(self.history):
            if msg.get("role") == "assistant":
                return msg.get("content", "")
        return ""
