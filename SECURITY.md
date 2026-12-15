# 安全策略 / Security Policy

## 支持的版本 / Supported versions

| 版本 | 是否接收安全修复 |
|------|------------------|
| `main` 分支 / 最新发布版 | ✅ |
| 更早的版本 | ❌ |

## 如何私下报告漏洞 / Reporting a vulnerability

请**不要**在公开 issue 中披露漏洞。

1. 打开本仓库的 **Security** 标签页；
2. 点击 **Report a vulnerability**（GitHub 私密漏洞报告）；
3. 尽量写清：影响范围、复现步骤、涉及的版本或提交。

本仓库不提供邮箱或电话作为报告渠道。我们会尽力在合理时间内确认并回复，修复发布后再公开细节。
这是个人维护的小项目，不承诺固定的响应时限。

## 范围 / Scope

本项目是离线运行的 Python 库，不开放网络服务。值得报告的例子：路径穿越或不安全的文件覆盖（例如 `safe_merge`、归档解包）、
不安全的反序列化、可被恶意输入触发的正则拒绝服务（ReDoS）。

---

**English.** Please do not open public issues for vulnerabilities. Use the Security tab → **Report a vulnerability**
(GitHub private vulnerability reporting). Include impact, reproduction steps and affected version/commit.
Supported: the `main` branch and the latest release. No email or phone channel is offered. This is a small
individually-maintained project, so no fixed response time is promised; details are published after a fix.
