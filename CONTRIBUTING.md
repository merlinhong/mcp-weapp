# Contributing to mcp-weapp

感谢你对本项目的关注！以下是参与贡献的指南。

## 准备工作

```bash
git clone https://github.com/hongjia/mcp-weapp.git
cd mcp-weapp
pip install -e ".[dev]"
```

## 运行测试

```bash
pytest tests/ -v
```

单测不依赖微信开发者工具，可离线运行。

## 提交 Pull Request

1. Fork 本仓库并创建功能分支：`git checkout -b feat/your-feature`
2. 编写代码并确保测试通过
3. 提交描述清晰的 commit message
4. 发起 Pull Request，说明改动目的和测试方法

## 报告 Bug

请通过 [Issues](https://github.com/hongjia/mcp-weapp/issues) 提交，包含：

- macOS 版本
- 微信开发者工具版本
- Python 版本
- 复现步骤和错误输出

## 代码风格

- 遵循 PEP 8
- 类型注解覆盖所有公共接口
- 中文注释优先（面向中文开发者）

## License

提交代码即表示你同意将贡献以 [MIT License](LICENSE) 授权。
