"""
hwasine_mini 微信小程序自动化 MCP 服务

提供以下工具供 Claude 调用：
  weapp_enable_auto   - 启用自动化模式（建立 WS 连接）
  weapp_navigate      - 导航到指定页面
  weapp_switch_tab    - 切换 Tab 页面
  weapp_navigate_back - 返回上一页
  weapp_re_launch     - 重启并打开指定页面
  weapp_current_page  - 获取当前页面信息
  weapp_screenshot    - 截图（返回 base64 PNG）
  weapp_get_element   - 查找 WXML 元素
  weapp_get_elements  - 查找所有匹配元素
  weapp_tap_element   - 点击元素
  weapp_element_text  - 获取元素文本
  weapp_scroll_to     - 页面滚动
  weapp_evaluate      - 执行 JS
  weapp_page_data     - 读取页面 data
  weapp_enable_log    - 开启 console 日志收集
  weapp_get_console_log - 获取 console 日志
  weapp_build         - 构建项目（pnpm build:weapp）
"""

import asyncio
import json
import subprocess
from typing import Optional

from mcp.server.fastmcp import FastMCP

from mcp_weapp.automator import AutomatorError, get_client
from mcp_weapp.config import get_config

app = FastMCP("weapp-automator", instructions="""
微信小程序自动化工具集（mcp-weapp）。
工作流程：
1. weapp_enable_auto - 首先启用自动化模式
2. weapp_navigate    - 导航到目标页面
3. weapp_screenshot  - 截图验证 UI
4. weapp_tap_element - 点击按钮/元素
5. weapp_get_console_log - 检查控制台错误
""")


# ──────────────────────────────────────────────
# 连接管理
# ──────────────────────────────────────────────

@app.tool()
async def weapp_enable_auto() -> str:
    """
    启用微信开发者工具自动化模式，建立 WebSocket 连接。
    必须在使用其他 weapp_* 工具前调用。
    开发者工具需已打开目标项目。
    """
    client = get_client()
    return await client.enable_auto()


# ──────────────────────────────────────────────
# 页面导航
# ──────────────────────────────────────────────

@app.tool()
async def weapp_navigate(page_path: str) -> str:
    """
    导航到指定小程序页面。

    Args:
        page_path: 页面路径，以 /pages/ 开头，例如 /pages/booking/index

    Returns:
        导航后的当前页面信息（path + query）
    """
    client = get_client()
    result = await client.navigate_to(page_path)
    return json.dumps(result, ensure_ascii=False)


@app.tool()
async def weapp_switch_tab(tab_path: str) -> str:
    """
    切换到 Tab 页面（底部导航栏页面）。

    Args:
        tab_path: Tab 页面路径，例如 /pages/index/index
    """
    client = get_client()
    result = await client.switch_tab(tab_path)
    return json.dumps(result, ensure_ascii=False)


@app.tool()
async def weapp_navigate_back() -> str:
    """返回上一页"""
    client = get_client()
    result = await client.navigate_back()
    return json.dumps(result, ensure_ascii=False)


@app.tool()
async def weapp_re_launch(page_path: str) -> str:
    """
    重启并打开指定页面（清空页面栈）。

    Args:
        page_path: 页面路径，例如 /pages/index/index
    """
    client = get_client()
    result = await client.re_launch(page_path)
    return json.dumps(result, ensure_ascii=False)


@app.tool()
async def weapp_current_page() -> str:
    """
    获取当前显示的页面信息，返回 pageId、path、query。
    可用于验证导航是否成功。
    """
    client = get_client()
    result = await client.current_page()
    return json.dumps(result, ensure_ascii=False)


# ──────────────────────────────────────────────
# 截图
# ──────────────────────────────────────────────

@app.tool()
async def weapp_screenshot(save_path: Optional[str] = None) -> list:
    """
    截取小程序模拟器当前画面。

    Args:
        save_path: 可选，PNG 保存路径（如 /tmp/weapp_shot.png）

    Returns:
        包含 base64 PNG 图片数据的内容列表，Claude 可直接视觉分析
    """
    client = get_client()
    path = save_path or "/tmp/weapp_screenshot.png"
    b64 = await client.screenshot(save_path=path)
    if not b64:
        return [{"type": "text", "text": "截图失败，返回数据为空"}]
    return [
        {"type": "text", "text": f"截图成功，已保存到 {path}"},
        {"type": "image", "data": b64, "mimeType": "image/png"},
    ]


# ──────────────────────────────────────────────
# 元素操作
# ──────────────────────────────────────────────

@app.tool()
async def weapp_get_element(selector: str, page_id: Optional[int] = None) -> str:
    """
    在当前页面查找 WXML 元素。

    Args:
        selector: WXML 选择器，支持 .class、#id、tag 形式
                  例如 .btn-booking、#submit-btn、view
        page_id: 可选，指定页面 ID（默认使用当前页面）

    Returns:
        元素信息（elementId、tagName 等），未找到返回 null
    """
    client = get_client()
    el = await client.get_element(selector, page_id)
    if el is None:
        return f"未找到元素: {selector}"
    return json.dumps(el, ensure_ascii=False)


@app.tool()
async def weapp_get_elements(selector: str, page_id: Optional[int] = None) -> str:
    """
    查找所有匹配的 WXML 元素列表。

    Args:
        selector: WXML 选择器
        page_id: 可选，指定页面 ID

    Returns:
        元素列表（JSON 数组）
    """
    client = get_client()
    els = await client.get_elements(selector, page_id)
    return json.dumps(els, ensure_ascii=False)


@app.tool()
async def weapp_tap_element(selector: str, page_id: Optional[int] = None) -> str:
    """
    点击指定 WXML 元素（触发 tap 事件）。

    Args:
        selector: WXML 选择器，例如 .btn-booking、.sidebar-item
        page_id: 可选，指定页面 ID

    Returns:
        操作结果描述
    """
    client = get_client()
    result = await client.tap_element(selector, page_id)
    return result


@app.tool()
async def weapp_element_text(selector: str, page_id: Optional[int] = None) -> str:
    """
    获取元素的文本内容。

    Args:
        selector: WXML 选择器
        page_id: 可选，指定页面 ID
    """
    client = get_client()
    text = await client.element_text(selector, page_id)
    return text


@app.tool()
async def weapp_scroll_to(scroll_top: int) -> str:
    """
    滚动当前页面到指定位置。

    Args:
        scroll_top: 纵向滚动距离（像素）
    """
    client = get_client()
    await client.scroll_to(scroll_top)
    return f"已滚动到 scrollTop={scroll_top}"


# ──────────────────────────────────────────────
# JS 执行与数据读取
# ──────────────────────────────────────────────

@app.tool()
async def weapp_evaluate(code: str) -> str:
    """
    在小程序 App 上下文执行 JavaScript，返回执行结果。

    Args:
        code: JS 代码字符串（函数体或表达式）
              例如: "function() { return getApp().globalData.userInfo; }"

    Returns:
        JS 执行结果（JSON 序列化）
    """
    client = get_client()
    result = await client.evaluate(code)
    return json.dumps(result, ensure_ascii=False)


@app.tool()
async def weapp_page_data(path: str = "", page_id: Optional[int] = None) -> str:
    """
    读取当前页面的 data（setData 数据）。

    Args:
        path: 数据路径，为空则返回全部 data
              例如: "userInfo.name"、"list[0].title"
        page_id: 可选，指定页面 ID

    Returns:
        页面数据（JSON）
    """
    client = get_client()
    data = await client.page_data(path, page_id)
    return json.dumps(data, ensure_ascii=False)


# ──────────────────────────────────────────────
# Console 日志
# ──────────────────────────────────────────────

@app.tool()
async def weapp_enable_log() -> str:
    """开启 console 日志收集（调用后 weapp_get_console_log 才有数据）"""
    client = get_client()
    await client.enable_log()
    return "console 日志收集已开启"


@app.tool()
async def weapp_get_console_log() -> str:
    """
    获取并清空已收集的 console 日志（需先调用 weapp_enable_log）。
    可用于检查 JS 错误、业务日志等。

    Returns:
        日志列表（JSON），每条包含 level、args、timestamp
    """
    client = get_client()
    logs = await client.get_console_log()
    return json.dumps(logs, ensure_ascii=False)


# ──────────────────────────────────────────────
# 构建
# ──────────────────────────────────────────────

@app.tool()
async def weapp_build() -> str:
    """
    执行 pnpm build:weapp 构建小程序。

    Returns:
        构建输出（包含 ERROR/WARNING 信息）
    """
    cfg = get_config()
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        None,
        lambda: subprocess.run(
            ["pnpm", "build:weapp"],
            cwd=str(cfg.project_path),
            capture_output=True,
            text=True,
            timeout=120,
        ),
    )
    output = result.stdout + result.stderr
    status = "SUCCESS" if result.returncode == 0 else "FAILED"
    return f"[构建{status}] returncode={result.returncode}\n{output[-3000:]}"
