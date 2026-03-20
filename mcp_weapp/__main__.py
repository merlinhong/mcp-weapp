"""
python -m mcp_weapp 启动入口。
"""

import sys

from mcp_weapp.config import ConfigError, get_config


def main() -> None:
    # 启动前验证配置，给出友好的错误提示
    try:
        get_config()
    except ConfigError as e:
        print(f"[mcp-weapp] 配置错误: {e}", file=sys.stderr)
        sys.exit(1)

    # 延迟导入 server，避免 config 校验失败时触发 FastMCP 初始化
    from mcp_weapp.server import app
    app.run(transport="stdio")


if __name__ == "__main__":
    main()
