"""mcp-weapp: 微信小程序开发者工具 MCP 自动化服务"""

from mcp_weapp.automator import AutomatorError, MiniProgramClient, get_client
from mcp_weapp.config import Config, ConfigError, get_config

__version__ = "0.1.0"

__all__ = [
    "MiniProgramClient",
    "AutomatorError",
    "get_client",
    "Config",
    "ConfigError",
    "get_config",
]
