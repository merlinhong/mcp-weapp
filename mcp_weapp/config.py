"""
mcp-weapp 配置管理

所有配置通过环境变量注入，优先级：env var > 默认值。

必填：
  WEAPP_PROJECT  小程序项目根目录绝对路径

可选：
  WEAPP_CLI               微信开发者工具 cli 路径（macOS 默认值已内置）
  WEAPP_WS_PORT           auto-port，默认 19222
  WEAPP_HTTP_PORT         微信 HTTP API 端口，留空则自动发现
  WEAPP_CONNECT_TIMEOUT   WS 握手超时（秒），默认 2.0
  WEAPP_SEND_TIMEOUT      RPC 调用超时（秒），默认 15.0
  WEAPP_MAX_RETRIES       重连最大次数，默认 3
  WEAPP_AUTO_START_CLI    是否自动启动 cli，默认 true
  WEAPP_LOG_BUFFER_SIZE   console log 缓冲条数上限，默认 1000
"""

from __future__ import annotations

import os
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


_DEFAULT_CLI = "/Applications/wechatwebdevtools.app/Contents/MacOS/cli"


class ConfigError(ValueError):
    """配置错误（必填项缺失或路径不合法）"""


def discover_http_port() -> int:
    """
    自动发现微信开发者工具 HTTP API 端口（macOS 专用）。

    算法：
    1. pgrep 找微信开发者工具进程 PID
    2. lsof 列出该进程监听的所有 127.0.0.1 端口
    3. HTTP 探测过滤出返回 HTTP 响应的端口（Express API）

    Returns:
        HTTP API 端口号

    Raises:
        RuntimeError: 未检测到进程或无法找到 HTTP 端口
    """
    # 1. 找进程 PID
    result = subprocess.run(
        ["pgrep", "-f", "wechatwebdevtools"],
        capture_output=True,
        text=True,
    )
    pids = [p.strip() for p in result.stdout.strip().split() if p.strip()]
    if not pids:
        raise RuntimeError(
            "未检测到微信开发者工具进程，请先打开微信开发者工具并加载项目。\n"
            "或手动设置 WEAPP_HTTP_PORT 环境变量跳过自动发现。"
        )

    # 2. lsof 列出该进程的所有 127.0.0.1 LISTEN 端口
    lsof_result = subprocess.run(
        ["lsof", "-i", "-P", "-n", "-a", "-p", ",".join(pids)],
        capture_output=True,
        text=True,
    )
    ports: list[int] = []
    for line in lsof_result.stdout.splitlines():
        if "127.0.0.1:" in line and "LISTEN" in line:
            try:
                # 格式示例：wechata 12345 user 42u IPv4 ... 127.0.0.1:63046 (LISTEN)
                addr_part = next(p for p in line.split() if "127.0.0.1:" in p)
                port = int(addr_part.split(":")[1])
                ports.append(port)
            except (StopIteration, ValueError, IndexError):
                continue

    if not ports:
        raise RuntimeError(
            f"微信开发者工具进程（PID: {', '.join(pids)}）没有监听任何 127.0.0.1 端口。\n"
            "请手动设置 WEAPP_HTTP_PORT 环境变量。"
        )

    # 3. HTTP 探测：找到返回 HTTP 响应（非 WS upgrade）的端口
    for port in sorted(ports, reverse=True):  # 较大端口通常是 HTTP API
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/",
                headers={"User-Agent": "mcp-weapp-discovery/1.0"},
            )
            urllib.request.urlopen(req, timeout=0.5)
            # 200 OK 也认为是 HTTP 服务器
            return port
        except urllib.error.HTTPError:
            # 404/405 等错误说明是 HTTP 服务器（Express）
            return port
        except Exception:
            continue

    raise RuntimeError(
        f"无法在端口 {ports} 中找到微信开发者工具 HTTP API。\n"
        "请手动设置 WEAPP_HTTP_PORT 环境变量。"
    )


@dataclass(frozen=True)
class Config:
    """mcp-weapp 运行时配置（不可变）"""

    project_path: Path
    """小程序项目根目录（必填）"""

    cli_path: Path
    """微信开发者工具 cli 可执行文件路径"""

    ws_port: int
    """WebSocket auto-port，默认 19222"""

    http_port: int
    """微信 HTTP API 端口，0 表示待自动发现"""

    connect_timeout: float
    """WebSocket 握手超时（秒）"""

    send_timeout: float
    """单次 RPC 调用超时（秒）"""

    max_retries: int
    """重连最大次数"""

    auto_start_cli: bool
    """连接失败时是否自动启动 cli auto"""

    log_buffer_size: int
    """console log 缓冲条数上限"""

    @classmethod
    def from_env(cls) -> "Config":
        """从环境变量加载配置，必填项缺失时抛出 ConfigError。"""
        project_raw = os.environ.get("WEAPP_PROJECT", "").strip()
        if not project_raw:
            raise ConfigError(
                "环境变量 WEAPP_PROJECT 未设置。\n"
                "请在 .mcp.json 的 env 中指定小程序项目路径，例如：\n"
                '  "WEAPP_PROJECT": "/Users/you/my-project"'
            )
        project_path = Path(project_raw).expanduser().resolve()
        if not project_path.is_dir():
            raise ConfigError(
                f"WEAPP_PROJECT 指向的目录不存在: {project_path}\n"
                "请确认路径正确且目录存在。"
            )

        cli_path = Path(os.environ.get("WEAPP_CLI", _DEFAULT_CLI))

        http_port_raw = os.environ.get("WEAPP_HTTP_PORT", "").strip()
        http_port = int(http_port_raw) if http_port_raw else 0

        return cls(
            project_path=project_path,
            cli_path=cli_path,
            ws_port=int(os.environ.get("WEAPP_WS_PORT", "19222")),
            http_port=http_port,
            connect_timeout=float(os.environ.get("WEAPP_CONNECT_TIMEOUT", "2.0")),
            send_timeout=float(os.environ.get("WEAPP_SEND_TIMEOUT", "15.0")),
            max_retries=int(os.environ.get("WEAPP_MAX_RETRIES", "3")),
            auto_start_cli=os.environ.get("WEAPP_AUTO_START_CLI", "true").lower() == "true",
            log_buffer_size=int(os.environ.get("WEAPP_LOG_BUFFER_SIZE", "1000")),
        )

    def resolve_http_port(self) -> int:
        """
        返回有效的 HTTP 端口。
        若 http_port == 0（未显式配置），则触发自动发现。
        """
        if self.http_port != 0:
            return self.http_port
        return discover_http_port()


# 模块级单例（懒加载）
_config: Optional[Config] = None


def get_config() -> Config:
    """获取全局 Config 单例，首次调用时从环境变量加载。"""
    global _config
    if _config is None:
        _config = Config.from_env()
    return _config
