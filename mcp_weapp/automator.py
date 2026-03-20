"""
微信小程序自动化 WebSocket 客户端
协议基于 miniprogram-automator SDK（微信开发者工具内置）

使用前需通过 cli auto 启用自动化模式：
  /Applications/wechatwebdevtools.app/Contents/MacOS/cli \\
    --port {HTTP_PORT} auto --project {PROJECT_PATH} --auto-port {WS_PORT}
"""

from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import uuid
from collections import deque
from typing import Any, Optional

import websockets

from mcp_weapp.config import Config, get_config


class AutomatorError(Exception):
    """微信开发者工具自动化操作错误"""


class MiniProgramClient:
    def __init__(self, cfg: Config):
        self._cfg = cfg
        self.ws: Optional[Any] = None
        self._log_buffer: deque = deque(maxlen=cfg.log_buffer_size)
        self._pending: dict[str, asyncio.Future] = {}
        self._recv_task: Optional[asyncio.Task] = None
        self._cli_proc: Optional[subprocess.Popen] = None
        # 串行化重连，防止并发重连启动多个 cli 进程
        self._connect_lock: asyncio.Lock = asyncio.Lock()
        # 保护 _pending dict 的并发读写
        self._pending_lock: asyncio.Lock = asyncio.Lock()

    # ──────────────────────────────────────────────
    # 连接管理
    # ──────────────────────────────────────────────

    async def enable_auto(self) -> str:
        """启用自动化模式并建立 WebSocket 连接。已连接则直接返回。"""
        async with self._connect_lock:
            if not self._is_disconnected():
                return f"已连接 ws://127.0.0.1:{self._cfg.ws_port}"

            # 先尝试直接连接（可能已经开启了）
            if await self._try_connect():
                return f"连接成功 ws://127.0.0.1:{self._cfg.ws_port}"

            if not self._cfg.auto_start_cli:
                raise AutomatorError(
                    f"无法连接到 ws://127.0.0.1:{self._cfg.ws_port}。\n"
                    "请确认微信开发者工具已打开并启用了自动化模式。\n"
                    "（WEAPP_AUTO_START_CLI=false，不会自动启动 cli）"
                )

            # 避免重复启动：检查已有 cli 进程是否存活
            if self._cli_proc is None or self._cli_proc.poll() is not None:
                http_port = self._cfg.resolve_http_port()
                self._cli_proc = subprocess.Popen(
                    [
                        str(self._cfg.cli_path),
                        "--port", str(http_port),
                        "auto",
                        "--project", str(self._cfg.project_path),
                        "--auto-port", str(self._cfg.ws_port),
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

            # 指数退避等待 WS 就绪
            if await self._wait_for_connection(self._cfg.max_retries):
                return f"自动化模式已启动，连接成功 ws://127.0.0.1:{self._cfg.ws_port}"

            raise AutomatorError(
                f"无法连接到 ws://127.0.0.1:{self._cfg.ws_port}，"
                f"已重试 {self._cfg.max_retries} 次。\n"
                "请确认微信开发者工具已打开目标项目。"
            )

    async def _wait_for_connection(self, max_retries: int) -> bool:
        """指数退避轮询 WS 是否就绪，返回是否成功连接。"""
        delay = 1.0
        for _ in range(max_retries):
            await asyncio.sleep(delay)
            if await self._try_connect():
                return True
            delay = min(delay * 2, 10.0)
        return False

    async def _try_connect(self) -> bool:
        """尝试建立 WebSocket 连接，成功返回 True，失败返回 False（不抛异常）。"""
        try:
            ws = await websockets.connect(
                f"ws://127.0.0.1:{self._cfg.ws_port}",
                open_timeout=self._cfg.connect_timeout,
            )
            self.ws = ws
            # 取消旧的接收循环（若有）
            if self._recv_task and not self._recv_task.done():
                self._recv_task.cancel()
                try:
                    await self._recv_task
                except asyncio.CancelledError:
                    pass
            self._recv_task = asyncio.create_task(self._recv_loop())
            return True
        except Exception:
            return False

    async def _recv_loop(self):
        """后台接收消息，分发给等待的 send() 调用或写入 log 缓冲。"""
        try:
            async for raw in self.ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                msg_id = msg.get("id")
                method = msg.get("method")

                if msg_id:
                    async with self._pending_lock:
                        fut = self._pending.pop(msg_id, None)
                    if fut and not fut.done():
                        fut.set_result(msg)
                elif method == "App.logAdded":
                    # deque(maxlen=N) 自动丢弃最老条目，无需手动限制
                    self._log_buffer.append(msg.get("params", {}))
        except asyncio.CancelledError:
            # 主动取消（重连时），不清理 _pending（由新连接接管）
            raise
        except Exception:
            # 连接意外断开，通知所有等待者
            async with self._pending_lock:
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(AutomatorError("WebSocket 连接已断开"))
                self._pending.clear()

    async def disconnect(self):
        """主动断开连接并清理资源。"""
        if self._recv_task and not self._recv_task.done():
            self._recv_task.cancel()
            try:
                await self._recv_task
            except asyncio.CancelledError:
                pass
        if self.ws:
            await self.ws.close()
            self.ws = None

    # ──────────────────────────────────────────────
    # 连接状态检测
    # ──────────────────────────────────────────────

    def _is_disconnected(self) -> bool:
        if not self.ws:
            return True
        try:
            # websockets 13+: close_code 非 None 表示连接已关闭
            return self.ws.close_code is not None
        except Exception:
            return True

    # ──────────────────────────────────────────────
    # 基础通信
    # ──────────────────────────────────────────────

    async def send(self, method: str, params: Optional[dict] = None) -> dict:
        """
        发送 JSON-RPC 消息并等待响应，返回 result 字段。
        连接断开时自动重连一次后重试。
        """
        params = params or {}

        if self._is_disconnected():
            await self.enable_auto()

        return await self._send_once(method, params, allow_reconnect=True)

    async def _send_once(
        self, method: str, params: dict, *, allow_reconnect: bool
    ) -> dict:
        """执行一次 RPC 发送，发送失败时若 allow_reconnect 则重连后重试。"""
        loop = asyncio.get_running_loop()
        msg_id = str(uuid.uuid4())
        fut = loop.create_future()

        async with self._pending_lock:
            self._pending[msg_id] = fut

        payload = json.dumps({"id": msg_id, "method": method, "params": params})

        try:
            await self.ws.send(payload)
        except Exception:
            # 发送失败，清理当前 future
            async with self._pending_lock:
                self._pending.pop(msg_id, None)
            if not fut.done():
                fut.cancel()

            if not allow_reconnect:
                raise AutomatorError(f"方法 {method} 发送失败（重连后仍失败）")

            # 重连一次后重试（allow_reconnect=False 防止无限递归）
            await self.enable_auto()
            return await self._send_once(method, params, allow_reconnect=False)

        try:
            # asyncio.shield 防止外部 cancel 导致 fut 被取消
            resp = await asyncio.wait_for(
                asyncio.shield(fut), timeout=self._cfg.send_timeout
            )
        except asyncio.TimeoutError:
            async with self._pending_lock:
                self._pending.pop(msg_id, None)
            raise AutomatorError(
                f"方法 {method} 超时（{self._cfg.send_timeout}s）"
            )

        if "error" in resp:
            raise AutomatorError(
                f"{method} 错误: {resp['error'].get('message', resp['error'])}"
            )

        return resp.get("result", {})

    # ──────────────────────────────────────────────
    # 页面操作
    # ──────────────────────────────────────────────

    async def current_page(self) -> dict:
        return await self.send("App.getCurrentPage")

    async def page_stack(self) -> list:
        result = await self.send("App.getPageStack")
        return result.get("pageStack", [])

    async def navigate_to(self, url: str) -> dict:
        await self.send("App.callWxMethod", {"method": "navigateTo", "args": [{"url": url}]})
        await asyncio.sleep(2)
        return await self.current_page()

    async def navigate_back(self) -> dict:
        await self.send("App.callWxMethod", {"method": "navigateBack", "args": [{}]})
        await asyncio.sleep(1)
        return await self.current_page()

    async def switch_tab(self, url: str) -> dict:
        await self.send("App.callWxMethod", {"method": "switchTab", "args": [{"url": url}]})
        await asyncio.sleep(2)
        return await self.current_page()

    async def re_launch(self, url: str) -> dict:
        await self.send("App.callWxMethod", {"method": "reLaunch", "args": [{"url": url}]})
        await asyncio.sleep(2)
        return await self.current_page()

    async def scroll_to(self, scroll_top: int, page_id: Optional[int] = None) -> None:
        await self.send("App.callWxMethod", {
            "method": "pageScrollTo",
            "args": [{"scrollTop": scroll_top, "duration": 0}],
        })

    # ──────────────────────────────────────────────
    # 截图
    # ──────────────────────────────────────────────

    async def screenshot(self, save_path: Optional[str] = None) -> str:
        """截图，返回 base64 字符串；若指定 save_path 则同时写文件。"""
        result = await self.send("App.captureScreenshot")
        data: str = result.get("data", "")
        if save_path and data:
            try:
                with open(save_path, "wb") as f:
                    f.write(base64.b64decode(data))
            except OSError as e:
                # 文件写入失败不影响返回 base64 数据
                pass
        return data

    # ──────────────────────────────────────────────
    # 元素操作
    # ──────────────────────────────────────────────

    async def _get_page_id(self, page_id: Optional[int]) -> int:
        if page_id is not None:
            return page_id
        page = await self.current_page()
        return page.get("pageId", 1)

    async def get_element(self, selector: str, page_id: Optional[int] = None) -> Optional[dict]:
        pid = await self._get_page_id(page_id)
        try:
            result = await self.send("Page.getElement", {"pageId": pid, "selector": selector})
            return result
        except AutomatorError:
            return None

    async def get_elements(self, selector: str, page_id: Optional[int] = None) -> list:
        pid = await self._get_page_id(page_id)
        try:
            result = await self.send("Page.getElements", {"pageId": pid, "selector": selector})
            return result.get("elements", [])
        except AutomatorError:
            return []

    async def tap_element(self, selector: str, page_id: Optional[int] = None) -> str:
        pid = await self._get_page_id(page_id)
        el = await self.get_element(selector, pid)
        if not el:
            raise AutomatorError(f"找不到元素: {selector}")
        element_id = el.get("elementId")
        await self.send("Element.callMethod", {
            "pageId": pid,
            "elementId": element_id,
            "method": "tap",
            "args": [],
        })
        await asyncio.sleep(0.5)
        return f"已点击元素 {selector}"

    async def element_text(self, selector: str, page_id: Optional[int] = None) -> str:
        pid = await self._get_page_id(page_id)
        el = await self.get_element(selector, pid)
        if not el:
            raise AutomatorError(f"找不到元素: {selector}")
        result = await self.send("Element.callMethod", {
            "pageId": pid,
            "elementId": el.get("elementId"),
            "method": "text",
            "args": [],
        })
        return result.get("result", "")

    # ──────────────────────────────────────────────
    # JS 执行
    # ──────────────────────────────────────────────

    async def evaluate(self, code: str) -> Any:
        """在 App 上下文执行 JS，返回结果。"""
        result = await self.send("App.callFunction", {
            "functionDeclaration": code,
            "args": [],
        })
        return result.get("result")

    async def page_data(self, path: str = "", page_id: Optional[int] = None) -> Any:
        """读取页面 data。"""
        pid = await self._get_page_id(page_id)
        result = await self.send("Page.getData", {"pageId": pid, "path": path})
        return result.get("data")

    # ──────────────────────────────────────────────
    # Console 日志
    # ──────────────────────────────────────────────

    async def enable_log(self) -> None:
        await self.send("App.enableLog")

    async def get_console_log(self) -> list:
        """获取并清空已收集的 console 日志。"""
        logs = list(self._log_buffer)
        self._log_buffer.clear()
        return logs


# 全局单例（懒加载，首次调用 get_client() 时根据 Config 初始化）
_client: Optional[MiniProgramClient] = None


def get_client() -> MiniProgramClient:
    """获取全局 MiniProgramClient 单例。"""
    global _client
    if _client is None:
        _client = MiniProgramClient(get_config())
    return _client
