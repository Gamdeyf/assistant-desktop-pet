"""示例工具:同一模块里可以放多个工具类,类 docstring 就是工具说明"""

import fnmatch
import os
import shutil
import subprocess
import sys
from datetime import datetime

import openai

from Modules.Stream import Config, Module

module = Module("Tools")
module.log_write("示例工具模块加载")


def _decode_output(raw: bytes) -> str:
    """命令输出解码:优先 UTF-8,退回 GBK(Windows 控制台),再兜底替换。"""
    if not raw:
        return ""
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


class Run_command:
    """执行系统命令(cmd 语法,支持 start/管道),可等待结果或后台启动"""

    MAX_OUTPUT = 8000

    def run(self, command: str, background: bool = False, timeout: int = 30) -> str:
        """运行一条系统命令并返回结果。

        Args:
            command: 要执行的命令,Windows cmd 语法,如 "dir"、"start notepad"、"ping -n 1 baidu.com"
            background: True 则分离后台启动(等同 start),立即返回不等结果
            timeout: 非后台模式下等待命令完成的最长秒数
        """
        command = command.strip()
        if not command:
            return "命令为空"

        if background:
            flags = 0
            if sys.platform == "win32":
                # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP:脱离当前进程树
                flags = 0x00000008 | 0x00000200
            try:
                proc = subprocess.Popen(command, shell=True, creationflags=flags)
                return f"已后台启动: {command} (PID {proc.pid})"
            except Exception as e:
                return f"后台启动失败: {e}"

        try:
            result = subprocess.run(
                command, shell=True, capture_output=True,
                timeout=max(1, int(timeout)),
            )
        except subprocess.TimeoutExpired:
            return f"命令超时({timeout}s): {command}"
        except Exception as e:
            return f"命令执行失败: {e}"

        out = _decode_output(result.stdout)
        err = _decode_output(result.stderr)
        text = out
        if err:
            text += ("\n" if text else "") + "[stderr] " + err
        text = text.strip() or "(无输出)"
        if len(text) > self.MAX_OUTPUT:
            text = text[:self.MAX_OUTPUT] + "\n...(输出过长,已截断)"
        return f"退出码 {result.returncode}\n{text}"


class CurrentTime:
    """获取当前时间,可指定格式"""

    def run(self, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
        """返回格式化后的当前时间。

        Args:
            fmt: strftime 格式串,如 %Y-%m-%d、%H:%M
        """
        return datetime.now().strftime(fmt)


class Call_for_help:
    """向云端大模型寻求帮助"""

    def run(self, prompt: str) -> str:
        """把问题发给云端模型,返回一次性的文字回复。

        Args:
            prompt: 要询问云端模型的完整问题
        """
        model = Config().agent_model
        cloud = model.get("cloud", {}) or {}
        # 本地模型开启"配合云端"时使用云端设置,否则用模型自身的远程配置
        if model.get("local") and cloud.get("enabled"):
            source = cloud
        else:
            source = model

        url = source.get("url", "")
        if not url:
            return "未配置云端模型地址"

        client = openai.OpenAI(
            api_key=source.get("api_key") or "none",
            base_url=url,
        )
        resp = client.chat.completions.create(
            model=source.get("name") or model.get("name"),
            messages=[{"role": "user", "content": prompt}],
        )
        return resp.choices[0].message.content or ""

class Open_file:
    """用默认应用打开文件，或者打开应用"""

    def run(self, path: str) -> str:
        """打开文件、文件夹或应用,返回执行结果。

        Args:
            path: 文件/文件夹的完整路径,或 PATH 中可找到的应用名
        """
        target = os.path.expanduser(path.strip().strip('"').strip("'"))
        if not target:
            return "路径为空"

        if not os.path.exists(target):
            # 不是路径时尝试按应用名在 PATH 中查找
            found = shutil.which(target)
            if not found:
                return f"路径或应用不存在: {target}"
            target = found

        try:
            if sys.platform == "win32":
                os.startfile(target)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", target])
            else:
                subprocess.Popen(["xdg-open", target])
        except Exception as e:
            return f"打开失败: {e}"

        return f"已打开: {target}"


class List_dir:
    """查看指定文件夹目录,列出其中的文件和子文件夹"""

    def run(self, path: str = ".", show_hidden: bool = False) -> str:
        """列出目录内容;默认不显示隐藏项,最多显示 300 项。

        Args:
            path: 要查看的文件夹路径,默认当前目录
            show_hidden: 是否包含以 . 开头的隐藏项
        """
        target = os.path.expanduser(path.strip().strip('"').strip("'")) or "."
        if not os.path.exists(target):
            return f"路径不存在: {target}"
        if not os.path.isdir(target):
            return f"不是文件夹: {target}"

        try:
            entries = list(os.scandir(target))
        except OSError as e:
            return f"读取失败: {e}"

        if not show_hidden:
            entries = [e for e in entries if not e.name.startswith(".")]

        def sort_key(entry):
            try:
                is_dir = entry.is_dir()
            except OSError:
                is_dir = False
            return (not is_dir, entry.name.lower())

        entries.sort(key=sort_key)

        limit = 300
        lines = [f"目录: {os.path.abspath(target)}"]
        for entry in entries[:limit]:
            try:
                if entry.is_dir():
                    lines.append(f"[目录] {entry.name}/")
                else:
                    lines.append(f"[文件] {entry.name}  {entry.stat().st_size} 字节")
            except OSError:
                lines.append(f"[未知] {entry.name}")

        if len(entries) > limit:
            lines.append(f"... 还有 {len(entries) - limit} 项未显示")
        if len(lines) == 1:
            lines.append("(空)")

        return "\n".join(lines)


class Read_file:
    """读取文本文件内容"""

    MAX_CHARS = 20000

    def run(self, path: str, max_chars: int = 20000) -> str:
        """读取文本文件;默认最多返回 20000 个字符。

        Args:
            path: 文本文件路径
            max_chars: 返回的最大字符数,超出部分截断
        """
        target = os.path.expanduser(path.strip().strip('"').strip("'"))
        if not target:
            return "路径为空"
        if not os.path.exists(target):
            return f"文件不存在: {target}"
        if not os.path.isfile(target):
            return f"不是文件: {target}"

        limit = max(1, int(max_chars))
        try:
            with open(target, encoding="utf-8", errors="replace") as f:
                text = f.read(limit + 1)
        except OSError as e:
            return f"读取失败: {e}"

        if len(text) > limit:
            return text[:limit] + f"\n...(内容过长,已截断,共超过 {limit} 字符)"
        return text or "(空文件)"


class Write_file:
    """写入文本文件,可追加或覆盖"""

    def run(self, path: str, content: str, append: bool = False) -> str:
        """写入文本文件;append 为 True 时追加,否则覆盖。父目录不存在会自动创建。

        Args:
            path: 目标文件路径
            content: 要写入的文本内容
            append: 是否追加到文件末尾
        """
        target = os.path.expanduser(path.strip().strip('"').strip("'"))
        if not target:
            return "路径为空"

        parent = os.path.dirname(target)
        try:
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(target, "a" if append else "w", encoding="utf-8") as f:
                f.write(content)
        except OSError as e:
            return f"写入失败: {e}"

        action = "追加" if append else "写入"
        return f"已{action} {len(content)} 个字符到: {os.path.abspath(target)}"


class Ask_user:
    """向用户弹出输入框询问问题并等待回答"""

    # 主线程桥:对话在工作线程运行时由窗口注入 callable(question, default) -> str
    _ask_hook = None

    def run(self, question: str, default: str = "") -> str:
        """弹出输入框向用户提问,返回用户输入的内容;用户取消时返回提示。

        Args:
            question: 要展示给用户的问题
            default: 输入框中的默认文本,可留空
        """
        if Ask_user._ask_hook is not None:
            return Ask_user._ask_hook(question, default)
        try:
            from PySide6.QtWidgets import QApplication, QInputDialog
        except ImportError:
            return "当前环境没有图形界面,无法询问用户"

        app = QApplication.instance()
        if app is None:
            return "图形界面未初始化,无法询问用户"

        text, ok = QInputDialog.getText(None, "助手询问", question, default=default)
        if not ok:
            return "用户取消了回答"
        text = text.strip()
        return text if text else "用户未输入内容"


class Find_file:
    """在指定目录及子目录中按文件名查找文件"""

    IGNORE_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv"}

    def run(self, name: str, path: str = ".", max_results: int = 50) -> str:
        """按文件名查找,支持 * ? 通配符,返回匹配的完整路径。

        Args:
            name: 文件名或通配符模式,如 report、*.png
            path: 搜索的根目录,默认当前目录
            max_results: 最多返回的匹配数量
        """
        keyword = name.strip().strip('"').strip("'")
        if not keyword:
            return "文件名不能为空"

        root = os.path.expanduser(path.strip().strip('"').strip("'")) or "."
        if not os.path.exists(root):
            return f"路径不存在: {root}"
        if not os.path.isdir(root):
            return f"不是文件夹: {root}"

        limit = max(1, int(max_results))
        use_glob = any(ch in keyword for ch in "*?[]")
        pattern = keyword.lower()
        matches = []

        try:
            for current, dirs, files in os.walk(root):
                dirs[:] = [
                    d
                    for d in dirs
                    if d not in self.IGNORE_DIRS and not d.startswith(".")
                ]
                for filename in files:
                    lowered = filename.lower()
                    hit = (
                        fnmatch.fnmatch(lowered, pattern)
                        if use_glob
                        else pattern in lowered
                    )
                    if hit:
                        matches.append(
                            os.path.abspath(os.path.join(current, filename))
                        )
                        if len(matches) >= limit:
                            break
                if len(matches) >= limit:
                    break
        except OSError as e:
            return f"查找失败: {e}"

        if not matches:
            return f"未找到匹配 {keyword} 的文件"

        header = f"找到 {len(matches)} 个文件"
        if len(matches) >= limit:
            header += f"(已限制为 {limit} 个)"
        return header + "\n" + "\n".join(matches)
