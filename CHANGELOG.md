# Changelog

格式参考 [Keep a Changelog](https://keepachangelog.com/)，版本号遵循 [SemVer](https://semver.org/)。

## [Unreleased]

### Added
- 开源治理文件：CONTRIBUTING、CODE_OF_CONDUCT、SECURITY、THIRD_PARTY_NOTICES，以及 issue / PR 模板。
- 每个 `.py` 文件加入 `SPDX-License-Identifier: MIT` 头。
- `pyproject.toml` 使用 SPDX 许可证表达式（`license = "MIT"`）并随包分发 LICENSE；构建后端要求升到 `setuptools>=77`。

## [0.1.0]

### Added
- 首个版本：纠错台账、纠错捕获、发送前拦截、巡检、回归、外部复查与 `safe_merge`、记忆检索打分、一次性 turn token、`sca` 命令行与演示。
- 零运行时依赖；可选 MiniLM 嵌入。
