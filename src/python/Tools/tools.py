"""示例工具:同一模块里可以放多个工具类,类 docstring 就是工具说明"""

from datetime import datetime


class CurrentTime:
    """获取当前时间,可指定格式"""

    def run(self, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
        return datetime.now().strftime(fmt)


class Calculator:
    """计算两个数的加减乘除"""

    def run(self, a: float, b: float, op: str = "+") -> float:
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            return a / b
        raise ValueError(f"不支持的运算符: {op}")
