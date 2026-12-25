"""基于 embedding 的本地向量库(RAG)

- 嵌入统一走 OpenAI 兼容 /v1/embeddings,支持三种引擎:
  ollama 服务 / 内置 llama-server(llama.cpp) / 远程 API
- 向量以二进制 BLOB 存入 SQLite,检索按 dim 过滤(换模型不炸库)
- 用 scope 区分记忆:user(用户画像)/ agent(经验能力)
- 检索时按余弦相似度返回最相关的文本
"""
import array
import math
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import openai

from Modules.ManualError import MemoryStoreError
from Modules.Stream import Config, Module

module = Module("RAG")


class VectorStore:
    """本地向量库,按 scope 区分记忆类型。"""

    def __init__(self, model: str = "qwen3-embedding:0.6b", db_path: str | None = None):
        config = Config()
        self.model = model
        self.db_path = db_path or os.path.join(config.data_path, config.rag_db_path)
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()
        module.log_write(f"初始化向量库 {self.db_path} model={self.model}")

    @contextmanager
    def _open(self):
        """打开连接,自动提交事务并关闭,避免文件被占用。"""
        conn = sqlite3.connect(self.db_path)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self):
        try:
            with self._open() as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS memories ("
                    "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
                    "  scope TEXT NOT NULL DEFAULT 'agent',"
                    "  text TEXT NOT NULL,"
                    "  vector BLOB NOT NULL,"
                    "  dim INTEGER NOT NULL"
                    ")"
                )
                # 旧表升级：补充 scope 字段。
                cols = [row[1] for row in conn.execute("PRAGMA table_info(memories)")]
                if "scope" not in cols:
                    conn.execute(
                        "ALTER TABLE memories ADD COLUMN scope TEXT NOT NULL DEFAULT 'agent'"
                    )
        except sqlite3.Error as e:
            module.log_write(f"初始化记忆库失败: {e}")
            raise MemoryStoreError(f"初始化记忆库失败: {e}") from e

    # ---------- 向量化 ----------
    def _client(self):
        """按 rag_model.engine 构造 OpenAI 兼容客户端(llama 引擎会拉起子进程)。"""
        rm = getattr(Config(), "rag_model", {}) or {}
        engine = rm.get("engine", "ollama")
        if engine == "llama":
            from Services.llama_server import get_manager
            mgr = get_manager()
            name = rm.get("name") or self.model
            gguf = mgr.resolve_gguf(name) or Path(mgr.program_path) / "data" / "models" / name
            base = mgr.ensure("embed", gguf)
            self.model = name
            return openai.OpenAI(api_key="none", base_url=base,
                                 timeout=60, max_retries=0)
        if engine == "remote":
            return openai.OpenAI(api_key=rm.get("api_key") or "none",
                                 base_url=rm.get("url") or "",
                                 timeout=60, max_retries=0)
        # 默认 ollama 服务
        return openai.OpenAI(api_key="ollama",
                             base_url="http://localhost:11434/v1",
                             timeout=60, max_retries=0)

    def embed(self, text: str) -> list[float]:
        try:
            rm = getattr(Config(), "rag_model", {}) or {}
            # llama-server 用 GGUF 文件名(去扩展名)作为模型别名
            model_id = Path(self.model).stem if rm.get("engine") == "llama" else self.model
            client = self._client()
            result = client.embeddings.create(model=model_id, input=[text])
            return list(result.data[0].embedding)
        except Exception as e:
            module.log_write(f"Embedding 失败: {e}")
            raise MemoryStoreError(f"Embedding 失败: {e}") from e

    # ---------- 写入 ----------
    def add(self, text: str, scope: str = "agent") -> None:
        """把一条文本向量化后以二进制存入数据库。"""
        vector = self.embed(text)
        blob = array.array("f", vector).tobytes()
        try:
            with self._open() as conn:
                conn.execute(
                    "INSERT INTO memories (scope, text, vector, dim) VALUES (?, ?, ?, ?)",
                    (scope, text, blob, len(vector)),
                )
        except sqlite3.Error as e:
            module.log_write(f"写入记忆失败: {e}")
            raise MemoryStoreError(f"写入记忆失败: {e}") from e
        module.log_write(f"写入记忆 scope={scope} len={len(text)}")

    def add_unique(self, text: str, scope: str = "agent") -> bool:
        """只在文本不存在时写入,返回是否真的写入。"""
        if self.has_text(text, scope):
            return False
        self.add(text, scope)
        return True

    def replace(self, text: str, scope: str = "user") -> None:
        """整体替换某个 scope 的内容(用于用户画像总结)。"""
        with self._open() as conn:
            conn.execute("DELETE FROM memories WHERE scope = ?", (scope,))
        self.add(text, scope)
        module.log_write(f"替换记忆 scope={scope}")

    # ---------- 查询 ----------
    def has_text(self, text: str, scope: str = "agent") -> bool:
        with self._open() as conn:
            row = conn.execute(
                "SELECT 1 FROM memories WHERE text = ? AND scope = ? LIMIT 1",
                (text, scope),
            ).fetchone()
        return row is not None

    def count(self, scope: str | None = None) -> int:
        with self._open() as conn:
            if scope:
                return conn.execute(
                    "SELECT COUNT(*) FROM memories WHERE scope = ?", (scope,)
                ).fetchone()[0]
            return conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]

    def all_texts(self, scope: str | None = None) -> list[str]:
        with self._open() as conn:
            if scope:
                rows = conn.execute(
                    "SELECT text FROM memories WHERE scope = ? ORDER BY id", (scope,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT text FROM memories ORDER BY id").fetchall()
        return [row[0] for row in rows]

    def all_items(self) -> list[tuple[int, str, str]]:
        """返回全部记忆 (id, scope, text),供记忆管理界面列出与删除。"""
        with self._open() as conn:
            rows = conn.execute(
                "SELECT id, scope, text FROM memories ORDER BY scope, id"
            ).fetchall()
        return [(r[0], r[1], r[2]) for r in rows]

    def delete(self, memory_id: int) -> None:
        """按 id 删除一条记忆。"""
        try:
            with self._open() as conn:
                conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        except sqlite3.Error as e:
            module.log_write(f"删除记忆失败: {e}")
            raise MemoryStoreError(f"删除记忆失败: {e}") from e
        module.log_write(f"删除记忆 id={memory_id}")

    def delete_scope(self, scope: str) -> int:
        """清空某个 scope 的全部记忆,返回删除条数。"""
        try:
            with self._open() as conn:
                cur = conn.execute("DELETE FROM memories WHERE scope = ?", (scope,))
                count = cur.rowcount
        except sqlite3.Error as e:
            module.log_write(f"清空记忆失败: {e}")
            raise MemoryStoreError(f"清空记忆失败: {e}") from e
        module.log_write(f"清空记忆 scope={scope} count={count}")
        return count

    def search(self, query: str, scope: str = "agent", top_k: int = 3) -> list[str]:
        """按余弦相似度返回某个 scope 下最相关的文本。"""
        if self.count(scope) == 0:
            return []

        q = self.embed(query)
        qn = math.sqrt(sum(x * x for x in q)) or 1.0

        with self._open() as conn:
            # 按维度过滤:更换嵌入模型后旧维度向量自动不参与检索
            rows = conn.execute(
                "SELECT text, vector FROM memories WHERE scope = ? AND dim = ?",
                (scope, len(q)),
            ).fetchall()

        scored = []
        for text, blob in rows:
            vec = array.array("f")
            vec.frombytes(blob)
            dot = sum(a * b for a, b in zip(q, vec))
            vn = math.sqrt(sum(x * x for x in vec)) or 1.0
            scored.append((dot / (qn * vn), text))

        scored.sort(reverse=True)
        return [text for _, text in scored[:top_k]]
