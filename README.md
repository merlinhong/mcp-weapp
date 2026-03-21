# mcp-weapp

MCP server for WeChat Mini Program DevTools automation on macOS.

让 Claude 直接操控微信开发者工具模拟器——导航页面、截图、点击元素、读取 console 日志、执行 JS、构建项目。

## 前置要求

- macOS（唯一支持平台）
- Python 3.10+
- 微信开发者工具已安装（`/Applications/wechatwebdevtools.app`）

## 安装

```bash
git clone https://github.com/merlinhong/mcp-weapp.git
cd mcp-weapp
pip install -e .
```

## 配置

在你的小程序项目根目录创建或修改 `.mcp.json`：

```json
{
  "mcpServers": {
    "weapp": {
      "command": "python3",
      "args": ["-m", "mcp_weapp"],
      "env": {
        "WEAPP_PROJECT": "/Users/you/my-miniprogram"
      }
    }
  }
}
```

> 如果 `python3` 不是 3.10+，请改为 `python3.11` 或 `python3.12`。

## 重要：使用前必须手动打开微信开发者工具

mcp-weapp 不负责启动微信开发者工具 GUI，只负责建立自动化连接。使用前请：

1. 手动打开微信开发者工具
2. 打开 `WEAPP_PROJECT` 指向的小程序项目
3. 确保已登录微信开发者账号

然后在 Claude 对话中调用 `weapp_enable_auto` 建立连接。

## 工具列表

| 工具 | 说明 |
|------|------|
| `weapp_enable_auto` | 启用自动化模式，建立 WebSocket 连接（必须第一个调用） |
| `weapp_navigate` | 导航到指定页面（非 Tab 页） |
| `weapp_switch_tab` | 切换到 Tab 页面（底部导航栏） |
| `weapp_navigate_back` | 返回上一页 |
| `weapp_re_launch` | 重启并打开指定页面（清空页面栈） |
| `weapp_current_page` | 获取当前页面信息（path、query、pageId） |
| `weapp_screenshot` | 截取模拟器画面（Claude 可直接视觉分析） |
| `weapp_get_element` | 查找 WXML 元素（支持 .class、#id、tag） |
| `weapp_get_elements` | 查找所有匹配元素 |
| `weapp_tap_element` | 点击元素 |
| `weapp_element_text` | 获取元素文本内容 |
| `weapp_scroll_to` | 页面滚动到指定位置 |
| `weapp_evaluate` | 在 App 上下文执行 JS |
| `weapp_page_data` | 读取页面 data（setData 数据） |
| `weapp_enable_log` | 开启 console 日志收集 |
| `weapp_get_console_log` | 获取并清空已收集的 console 日志 |
| `weapp_build` | 执行 `pnpm build:weapp` 构建 |

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `WEAPP_PROJECT` | — | **必填**，小程序项目根目录绝对路径 |
| `WEAPP_CLI` | `/Applications/wechatwebdevtools.app/Contents/MacOS/cli` | cli 可执行文件路径 |
| `WEAPP_WS_PORT` | `19222` | WebSocket auto-port（通常不需要改） |
| `WEAPP_HTTP_PORT` | 自动发现 | 微信 HTTP API 端口，留空则自动检测 |
| `WEAPP_CONNECT_TIMEOUT` | `2.0` | WebSocket 握手超时（秒） |
| `WEAPP_SEND_TIMEOUT` | `15.0` | 单次 RPC 调用超时（秒） |
| `WEAPP_MAX_RETRIES` | `3` | 重连最大次数（指数退避：1s, 2s, 4s...） |
| `WEAPP_AUTO_START_CLI` | `true` | 连接失败时是否自动启动 cli auto |
| `WEAPP_LOG_BUFFER_SIZE` | `1000` | console log 缓冲条数上限 |

## 典型工作流

```
weapp_enable_auto          # 1. 建立连接
weapp_navigate /pages/xxx  # 2. 导航到目标页面
weapp_screenshot           # 3. 截图验证 UI
weapp_enable_log           # 4. 开启日志收集
weapp_tap_element .btn     # 5. 点击按钮
weapp_get_console_log      # 6. 检查 console 错误
```

## 开发

```bash
pip install -e ".[dev]"
pytest tests/
```

单测不依赖微信开发者工具，可离线运行。

## License

MIT — 详见 [LICENSE](LICENSE) 文件。

## Contributing

欢迎提交 Issue 和 Pull Request，请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。
