"""automator.py 核心逻辑单元测试"""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mcp_weapp.automator import AutomatorError, MiniProgramClient
from mcp_weapp.config import Config


# ──────────────────────────────────────────────
# 辅助：模拟服务端立即回复
# ──────────────────────────────────────────────

def make_auto_reply(client: MiniProgramClient, result: dict):
    """
    返回一个 ws.send 替换函数：发送消息后立即把响应写入 _pending[msg_id]。
    用于模拟"服务器立即回复"场景。
    """
    async def fake_send(payload: str):
        data = json.loads(payload)
        msg_id = data["id"]
        # 在下一个事件循环 tick 回复，模拟异步响应
        loop = asyncio.get_running_loop()
        loop.call_soon(
            _resolve_pending, client, msg_id, result
        )

    return fake_send


def _resolve_pending(client: MiniProgramClient, msg_id: str, result: dict):
    """同步触发 pending future 完成（供 call_soon 使用）"""
    fut = client._pending.get(msg_id)
    if fut and not fut.done():
        fut.set_result({"id": msg_id, "result": result})


# ──────────────────────────────────────────────
# send() 核心逻辑
# ──────────────────────────────────────────────

async def test_send_success(client, mock_ws):
    """正常 send() 收到响应后解析 result"""
    mock_ws.send = make_auto_reply(client, {"ok": True})
    result = await client.send("App.getCurrentPage")
    assert result == {"ok": True}


async def test_send_timeout_clears_pending(client, mock_ws):
    """超时后 _pending 中不应有残留"""
    # ws.send 正常但永不触发响应
    mock_ws.send = AsyncMock()

    with pytest.raises(AutomatorError, match="超时"):
        await client.send("App.test")

    assert len(client._pending) == 0


async def test_send_params_none_uses_empty_dict(client, mock_ws):
    """params=None 时应传空 dict，不共享状态"""
    sent_payloads = []

    async def capture_send(payload: str):
        data = json.loads(payload)
        sent_payloads.append(data)
        # 立即回复
        msg_id = data["id"]
        fut = client._pending.get(msg_id)
        if fut and not fut.done():
            fut.set_result({"id": msg_id, "result": {}})

    mock_ws.send = capture_send

    await client.send("Method.A")
    await client.send("Method.B")

    assert sent_payloads[0]["params"] == {}
    assert sent_payloads[1]["params"] == {}
    # 确认是两个独立的 dict 对象
    assert sent_payloads[0]["params"] is not sent_payloads[1]["params"]


async def test_send_with_explicit_params(client, mock_ws):
    """send() 传入 params 时应正确序列化"""
    sent_payloads = []

    async def capture_send(payload: str):
        data = json.loads(payload)
        sent_payloads.append(data)
        fut = client._pending.get(data["id"])
        if fut and not fut.done():
            fut.set_result({"id": data["id"], "result": {}})

    mock_ws.send = capture_send
    await client.send("App.callWxMethod", {"method": "navigateTo", "args": [{"url": "/pages/home/index"}]})

    assert sent_payloads[0]["params"]["method"] == "navigateTo"


async def test_send_error_response_raises(client, mock_ws):
    """服务端返回 error 时应抛出 AutomatorError"""
    async def error_reply(payload: str):
        data = json.loads(payload)
        fut = client._pending.get(data["id"])
        if fut and not fut.done():
            fut.set_result({"id": data["id"], "error": {"message": "element not found"}})

    mock_ws.send = error_reply
    with pytest.raises(AutomatorError, match="element not found"):
        await client.send("Page.getElement", {"selector": ".missing"})


# ──────────────────────────────────────────────
# 重连逻辑
# ──────────────────────────────────────────────

async def test_reconnect_does_not_start_duplicate_cli(mock_config: Config):
    """enable_auto 在 cli 进程已存活时不应重复 Popen"""
    c = MiniProgramClient(mock_config)

    # 模拟一个存活的 cli 进程
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None  # poll() 返回 None 表示进程存活
    c._cli_proc = mock_proc

    with patch.object(c, "_try_connect", return_value=False), \
         patch("subprocess.Popen") as mock_popen, \
         patch.object(c, "_wait_for_connection", return_value=False):
        with pytest.raises(AutomatorError):
            await c.enable_auto()

        mock_popen.assert_not_called()


async def test_reconnect_starts_cli_when_not_running(mock_config: Config, tmp_path):
    """enable_auto 在 auto_start_cli=True 且无存活进程时应 Popen"""
    cfg = Config(
        project_path=tmp_path,
        cli_path=tmp_path / "fake_cli",
        ws_port=19222,
        http_port=9999,
        connect_timeout=0.1,
        send_timeout=0.5,
        max_retries=1,
        auto_start_cli=True,
        log_buffer_size=100,
    )
    c = MiniProgramClient(cfg)

    with patch.object(c, "_try_connect", return_value=False), \
         patch("subprocess.Popen") as mock_popen, \
         patch.object(c, "_wait_for_connection", return_value=False):
        mock_popen.return_value = MagicMock()
        with pytest.raises(AutomatorError):
            await c.enable_auto()

        mock_popen.assert_called_once()


async def test_auto_start_cli_false_raises_immediately(mock_config: Config):
    """auto_start_cli=False 时连接失败应直接报错，不启动 cli"""
    c = MiniProgramClient(mock_config)  # mock_config 的 auto_start_cli=False

    with patch.object(c, "_try_connect", return_value=False), \
         patch("subprocess.Popen") as mock_popen:
        with pytest.raises(AutomatorError, match="WEAPP_AUTO_START_CLI=false"):
            await c.enable_auto()

        mock_popen.assert_not_called()


# ──────────────────────────────────────────────
# console log 缓冲
# ──────────────────────────────────────────────

async def test_log_buffer_maxlen(client):
    """超过 maxlen 时自动丢弃最老的日志"""
    for i in range(150):  # log_buffer_size=100
        client._log_buffer.append({"i": i})

    assert len(client._log_buffer) == 100
    # 最老的 50 条（i=0~49）已被丢弃
    assert client._log_buffer[0] == {"i": 50}

    logs = await client.get_console_log()
    assert len(logs) == 100
    assert len(client._log_buffer) == 0  # 清空后为空


async def test_get_console_log_clears_buffer(client):
    """get_console_log() 调用后缓冲区应为空"""
    client._log_buffer.append({"level": "info", "args": ["hello"]})
    client._log_buffer.append({"level": "error", "args": ["oops"]})

    logs = await client.get_console_log()

    assert len(logs) == 2
    assert logs[0]["level"] == "info"
    assert len(client._log_buffer) == 0


# ──────────────────────────────────────────────
# _recv_loop 行为
# ──────────────────────────────────────────────

async def test_recv_loop_cancel_does_not_clear_pending(client, mock_ws):
    """_recv_loop 被取消时不应清空 _pending（其他并发 send 的 future 应保留）"""
    loop = asyncio.get_running_loop()
    # 手动放一个 pending future
    fut = loop.create_future()
    client._pending["test-id"] = fut

    # 启动 recv_loop 并立即取消
    task = asyncio.create_task(client._recv_loop())
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    # _pending 中的 future 应仍存在（未被清空）
    assert "test-id" in client._pending
    assert not fut.done()


async def test_recv_loop_connection_error_notifies_pending(client, mock_ws):
    """_recv_loop 因连接异常退出时应通知所有 pending future"""
    loop = asyncio.get_running_loop()

    fut1 = loop.create_future()
    fut2 = loop.create_future()
    client._pending["id-1"] = fut1
    client._pending["id-2"] = fut2

    # 让 ws 迭代时立即抛异常（模拟连接断开）
    async def broken_ws_iter():
        raise ConnectionResetError("connection reset")
        yield  # 使其成为 async generator

    mock_ws.__aiter__ = broken_ws_iter

    await client._recv_loop()

    # 两个 future 都应被设置为异常
    assert fut1.done() and fut1.exception() is not None
    assert fut2.done() and fut2.exception() is not None
    assert len(client._pending) == 0


# ──────────────────────────────────────────────
# 指数退避
# ──────────────────────────────────────────────

async def test_wait_for_connection_exponential_backoff(client):
    """_wait_for_connection 应按指数退避等待，最大间隔 10 秒"""
    delays = []

    original_sleep = asyncio.sleep

    async def capture_sleep(delay):
        delays.append(delay)
        # 不真正等待，立即返回

    connect_attempts = []

    async def failing_connect():
        connect_attempts.append(1)
        return False

    with patch("asyncio.sleep", capture_sleep), \
         patch.object(client, "_try_connect", failing_connect):
        result = await client._wait_for_connection(max_retries=4)

    assert result is False
    assert len(connect_attempts) == 4
    # 退避序列：1.0 → 2.0 → 4.0 → 8.0（未超 10.0）
    assert delays == [1.0, 2.0, 4.0, 8.0]


async def test_wait_for_connection_caps_at_10s(client):
    """退避延迟不超过 10 秒"""
    delays = []

    async def capture_sleep(delay):
        delays.append(delay)

    async def failing_connect():
        return False

    with patch("asyncio.sleep", capture_sleep), \
         patch.object(client, "_try_connect", failing_connect):
        await client._wait_for_connection(max_retries=6)

    # 超过 10 秒后应停在 10.0
    assert all(d <= 10.0 for d in delays)
    assert delays[-1] == 10.0
