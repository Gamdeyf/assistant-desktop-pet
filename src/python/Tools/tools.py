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


class CurrentTime:
    """获取当前时间,可指定格式"""

    def run(self, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
        return datetime.now().strftime(fmt)


class Call_for_help:
    """向云端大模型寻求帮助"""

    def run(self, prompt: str) -> str:
        """把问题发给云端模型,返回一次性的文字回复。"""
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
        """打开文件、文件夹或应用,返回执行结果。"""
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
        """列出目录内容;默认不显示隐藏项,最多显示 300 项。"""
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


class Find_file:
    """在指定目录及子目录中按文件名查找文件"""

    IGNORE_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv"}

    def run(self, name: str, path: str = ".", max_results: int = 50) -> str:
        """按文件名查找,支持 * ? 通配符,返回匹配的完整路径。"""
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
