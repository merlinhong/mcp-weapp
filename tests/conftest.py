"""pytest fixtures：mock WebSocket 和 Config"""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from mcp_weapp.config import Config


@pytest.fixture
def mock_ws():
    """模拟一个已连接的 WebSocket 对象"""
    ws = MagicMock()
    ws.close_code = None  # None 表示连接未关闭
    ws.send = AsyncMock()
    ws.close = AsyncMock()
    return ws


@pytest.fixture
def mock_config(tmp_path: Path) -> Config:
    """返回一个使用临时目录的测试 Config（不会真正启动 cli）"""
    return Config(
        project_path=tmp_path,
        cli_path=tmp_path / "fake_cli",  # 不存在也 OK，测试不会真正调用
        ws_port=19222,
        http_port=9999,  # 固定端口，避免触发自动发现
        connect_timeout=0.1,
        send_timeout=0.5,
        max_retries=2,
        auto_start_cli=False,  # 测试中不启动真实进程
        log_buffer_size=100,
    )


@pytest.fixture
def client(mock_config: Config, mock_ws):
    """返回一个注入了 mock ws 的 MiniProgramClient"""
    from mcp_weapp.automator import MiniProgramClient

    c = MiniProgramClient(mock_config)
    c.ws = mock_ws
    return c
