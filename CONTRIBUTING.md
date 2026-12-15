# 参与贡献 / Contributing

感谢你愿意改进这个项目。小而聚焦的改动最受欢迎。

## 准备环境

需要 Python 3.10 或更高版本。本项目零运行时依赖。

```bash
git clone https://github.com/DropNowOfficial/self-correcting-agent.git
cd self-correcting-agent
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

可选的语义嵌入（会下载第三方模型，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）：`pip install -e ".[embeddings]"`。测试不需要它。

## 运行测试

```bash
pytest
```

测试完全离线，提交前请确保全部通过。新增行为请同时补测试；修 bug 请先写一个会失败的用例。

## 代码风格

- 保持标准库优先、不引入新的运行时依赖（确需引入请先开 issue 讨论）。
- 遵循现有代码风格：类型标注、简短的 docstring、小函数。
- 每个 `.py` 文件开头保留 `# SPDX-License-Identifier: MIT`。
- 文档以中文为主，附简短英文说明即可。

## 提交 PR

1. 一个 PR 只做一件事，尽量小。
2. 说明「改了什么、为什么」，并关联相关 issue。
3. 通过测试后再请求评审。
4. 较大的设计变更，请先开 issue 讨论。

## 许可

提交贡献即表示你同意：你的贡献按本项目的 [MIT 许可证](LICENSE) 授权（入站即出站，inbound = outbound）。
**不需要** DCO 签名，也**不需要**签署 CLA。请只提交你有权按 MIT 授权的内容。

行为准则见 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)；安全问题请见 [SECURITY.md](SECURITY.md)，不要公开提 issue。

---

## English

Small, focused pull requests are welcome.

- **Setup:** Python 3.10+, `pip install -e ".[dev]"` in a virtualenv. There are no runtime dependencies.
- **Tests:** run `pytest`. The suite is fully offline and must pass before you open a PR. Add a test for new behaviour; for bug fixes, start with a failing test.
- **Style:** stdlib first, no new runtime dependencies without discussion, type hints, short docstrings, and keep the `# SPDX-License-Identifier: MIT` header at the top of every `.py` file.
- **PRs:** one concern per PR, explain what and why, open an issue first for larger design changes.
- **Licensing:** contributions are licensed under the project's [MIT License](LICENSE) (inbound = outbound). No DCO sign-off and no CLA are required.
- Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security issues privately as described in [SECURITY.md](SECURITY.md).
