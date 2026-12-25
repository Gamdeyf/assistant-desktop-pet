"""内置 llama.cpp 推理引擎(llama-server 子进程)管理。

程序自带 bin/llama/llama-server.exe(Vulkan 版,兼容各代 N 卡/A 卡/集显),
与 Ollama 服务、远程 API 三引擎并存:每个模型环节可独立选择引擎。

- 聊天与嵌入是不同实例(embedding 需 --embedding 标志),各自分配端口
- 同一 role 换模型时自动停旧起新;同模型复用已有进程
- 程序退出时统一终止子进程
"""
import json
import socket
import time
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QProcess

from Modules.Stream import Config, Module

module = Module("LlamaServer")

# 角色 -> 启动参数差异;chat 用完整上下文,embed 用小上下文省显存
_ROLE_DEFAULTS = {
    "chat": {"ctx": 8192, "ngl": "auto", "embedding": False},
    "summary": {"ctx": 4096, "ngl": "auto", "embedding": False},
    "embed": {"ctx": 2048, "ngl": 99, "embedding": True},
}


def _free_port() -> int:
    """向系统申请一个空闲端口。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LlamaServerManager(QObject):
    """单例:按 role 管理 llama-server 子进程。"""

    _instance = None

    def __init__(self, parent=None):
        super().__init__(parent)
        config = Config()
        self.program_path = Path(config.program_path)
        self.exe = self.program_path / "bin" / "llama" / "llama-server.exe"
        self.models_dir = Path(config.data_path) / "models"
        self._procs: dict[str, tuple[QProcess, int, str]] = {}  # role -> (proc, port, gguf)

    @classmethod
    def instance(cls) -> "LlamaServerManager":
        if cls._instance is None:
            cls._instance = LlamaServerManager()
        return cls._instance

    # ---------------- 能力探测 ----------------
    def available(self) -> bool:
        return self.exe.exists()

    def list_models(self) -> list[Path]:
        """data/models 下已就绪的 GGUF 文件。"""
        if not self.models_dir.exists():
            return []
        return sorted(self.models_dir.glob("*.gguf"))

    def resolve_gguf(self, name: str) -> Path | None:
        """按文件名或绝对路径定位 GGUF。"""
        if not name:
            return None
        p = Path(name)
        if p.is_absolute() and p.exists():
            return p
        cand = self.models_dir / name
        return cand if cand.exists() else None

    # ---------------- 实例生命周期 ----------------
    def ensure(self, role: str, gguf: str | Path) -> str:
        """确保 role 对应的实例已加载该 GGUF,返回 OpenAI 兼容 base_url。"""
        gguf = str(Path(gguf).resolve())
        cur = self._procs.get(role)
        if cur and cur[0].state() == QProcess.ProcessState.Running and cur[2] == gguf:
            return f"http://127.0.0.1:{cur[1]}/v1"
        self.stop(role)

        if not self.available():
            raise RuntimeError(f"内置引擎缺失: {self.exe}")
        if not Path(gguf).exists():
            raise RuntimeError(f"模型文件不存在: {gguf}")

        opts = _ROLE_DEFAULTS.get(role, _ROLE_DEFAULTS["chat"])
        port = _free_port()
        alias = Path(gguf).stem
        args = [
            "-m", gguf,
            "--alias", alias,
            "--port", str(port),
            "--ctx-size", str(opts["ctx"]),
            "--n-gpu-layers", str(opts["ngl"]),
            "--jinja",
        ]
        if opts["embedding"]:
            args.append("--embedding")
        proc = QProcess(self)
        proc.setProgram(str(self.exe))
        proc.setArguments(args)
        # 收集 stderr 便于排错,限制体积
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.start()
        self._procs[role] = (proc, port, gguf)
        module.log_write(f"启动 llama-server role={role} port={port} model={alias}")
        if not self._wait_ready(port, timeout=180):
            tail = bytes(proc.readAllStandardOutput()[-1500:]).decode("utf-8", "replace")
            self.stop(role)
            raise RuntimeError(f"llama-server 启动失败(role={role}): {tail[-300:]}")
        return f"http://127.0.0.1:{port}/v1"

    def _wait_ready(self, port: int, timeout: int) -> bool:
        """轮询 /health 直到模型加载完成。"""
        deadline = time.time() + timeout
        url = f"http://127.0.0.1:{port}/health"
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(url, timeout=2) as r:
                    body = json.loads(r.read().decode("utf-8", "replace"))
                    if body.get("status") == "ok":
                        return True
            except Exception:
                pass
            time.sleep(0.5)
        return False

    def stop(self, role: str):
        cur = self._procs.pop(role, None)
        if not cur:
            return
        proc = cur[0]
        if proc.state() != QProcess.ProcessState.NotRunning:
            proc.terminate()
            if not proc.waitForFinished(5000):
                proc.kill()
                proc.waitForFinished(2000)
        module.log_write(f"已停止 llama-server role={role}")

    def stop_model(self, gguf: str | Path):
        """删除/替换模型文件前,停掉正在使用它的实例。"""
        target = str(Path(gguf).resolve())
        for role, (_proc, _port, path) in list(self._procs.items()):
            if path == target:
                self.stop(role)

    def model_in_use(self, gguf: str | Path) -> bool:
        target = str(Path(gguf).resolve())
        return any(p == target for (_proc, _port, p) in self._procs.values())

    def shutdown(self):
        for role in list(self._procs):
            self.stop(role)


def get_manager() -> LlamaServerManager:
    return LlamaServerManager.instance()
