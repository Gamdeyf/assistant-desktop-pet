class AssistantError(Exception):
    """所有可预期错误的基类，便于 UI 统一捕获。"""
    ERROR_CODE = 0


class ModelError(AssistantError):
    """模型/配置相关错误。"""
    ERROR_CODE = 100


class FileNotFound(ModelError):
    ERROR_CODE = 101


class KeyLack(ModelError):
    ERROR_CODE = 102


class ConfigError(ModelError):
    """配置文件读写或解析失败。"""
    ERROR_CODE = 103


class ModelCallError(ModelError):
    """模型服务调用失败。"""
    ERROR_CODE = 104


class MemoryStoreError(ModelError):
    """向量库/记忆读写失败。"""
    ERROR_CODE = 105


class ProgramError(AssistantError):
    """程序资源/运行环境错误。"""
    ERROR_CODE = 200


class ToolError(ProgramError):
    """工具执行或注册失败。"""
    ERROR_CODE = 201


class ResourceError(ProgramError):
    """图片、样式、配置等资源缺失或损坏。"""
    ERROR_CODE = 202