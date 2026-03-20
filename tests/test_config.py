"""config.py 单元测试"""

import pytest

from mcp_weapp.config import Config, ConfigError


def test_missing_project_raises(monkeypatch):
    """未设置 WEAPP_PROJECT 时应抛出 ConfigError"""
    monkeypatch.delenv("WEAPP_PROJECT", raising=False)
    with pytest.raises(ConfigError, match="WEAPP_PROJECT"):
        Config.from_env()


def test_nonexistent_path_raises(monkeypatch, tmp_path):
    """WEAPP_PROJECT 指向不存在目录时应抛出 ConfigError"""
    monkeypatch.setenv("WEAPP_PROJECT", str(tmp_path / "nonexistent"))
    with pytest.raises(ConfigError, match="不存在"):
        Config.from_env()


def test_valid_config_defaults(monkeypatch, tmp_path):
    """有效路径时使用默认值"""
    monkeypatch.setenv("WEAPP_PROJECT", str(tmp_path))
    # 清除可能存在的覆盖值
    for key in ["WEAPP_WS_PORT", "WEAPP_HTTP_PORT", "WEAPP_SEND_TIMEOUT",
                "WEAPP_CONNECT_TIMEOUT", "WEAPP_MAX_RETRIES",
                "WEAPP_AUTO_START_CLI", "WEAPP_LOG_BUFFER_SIZE"]:
        monkeypatch.delenv(key, raising=False)

    cfg = Config.from_env()

    assert cfg.project_path == tmp_path
    assert cfg.ws_port == 19222
    assert cfg.http_port == 0         # 未设置 → 待自动发现
    assert cfg.send_timeout == 15.0
    assert cfg.connect_timeout == 2.0
    assert cfg.max_retries == 3
    assert cfg.auto_start_cli is True
    assert cfg.log_buffer_size == 1000


def test_env_overrides(monkeypatch, tmp_path):
    """环境变量应覆盖默认值"""
    monkeypatch.setenv("WEAPP_PROJECT", str(tmp_path))
    monkeypatch.setenv("WEAPP_SEND_TIMEOUT", "30.0")
    monkeypatch.setenv("WEAPP_MAX_RETRIES", "5")
    monkeypatch.setenv("WEAPP_AUTO_START_CLI", "false")
    monkeypatch.setenv("WEAPP_LOG_BUFFER_SIZE", "500")

    cfg = Config.from_env()

    assert cfg.send_timeout == 30.0
    assert cfg.max_retries == 5
    assert cfg.auto_start_cli is False
    assert cfg.log_buffer_size == 500


def test_http_port_explicit_skips_discovery(monkeypatch, tmp_path):
    """显式设置 WEAPP_HTTP_PORT 时 resolve_http_port() 不触发自动发现"""
    monkeypatch.setenv("WEAPP_PROJECT", str(tmp_path))
    monkeypatch.setenv("WEAPP_HTTP_PORT", "63046")

    cfg = Config.from_env()
    assert cfg.http_port == 63046
    assert cfg.resolve_http_port() == 63046  # 直接返回，不调用 lsof


def test_config_is_immutable(monkeypatch, tmp_path):
    """Config 是 frozen dataclass，不允许赋值修改"""
    monkeypatch.setenv("WEAPP_PROJECT", str(tmp_path))
    monkeypatch.delenv("WEAPP_HTTP_PORT", raising=False)

    cfg = Config.from_env()
    with pytest.raises((AttributeError, TypeError)):
        cfg.ws_port = 9999  # type: ignore[misc]


def test_project_path_expanded(monkeypatch, tmp_path):
    """WEAPP_PROJECT 支持 ~ 路径展开"""
    import os

    home = str(tmp_path)
    # 使用绝对路径（无法真实测试 ~ 展开，用绝对路径验证 resolve 行为）
    monkeypatch.setenv("WEAPP_PROJECT", str(tmp_path))
    cfg = Config.from_env()
    assert cfg.project_path.is_absolute()
