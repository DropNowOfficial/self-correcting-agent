# self-correcting-agent

**同一个错不犯第二次：让长期 Agent 越用越准。**

一个很小、零依赖的 Python 框架，把「用户纠正一次」变成「系统永远记得、并且能被测出来有没有真的改掉」的规则。
它抽取自一个连续运行约 68 天的个人 Agent 系统，只保留通用的自学习 / 防复发机制。

> **English summary.** A small, dependency-free Python framework for long-running agents that learn from user
> corrections and avoid repeating mistakes. A correction becomes a ledger entry (draft → live → shelved/retired/merged),
> which is enforced in five places: retrieval into the prompt brief, a pre-send gate that blocks violating drafts,
> a daily patrol over what was actually sent, regression cases, and effectiveness tracking (a rule whose violations
> keep rising is flagged as ineffective). Also included: memory retrieval scoring (relevance/recency/importance + MMR),
> one-shot turn tokens against duplicate sends, and a safe workflow for packaging the system for another model's review
> and merging its proposals back. Tests run offline (hashing-embedder fallback). See `docs/` and `DECISIONS.md`.

---

## 它解决什么问题

长对话 / 长周期运行的 Agent 有三个老毛病：

1. **失忆**：聊到第 100 轮，前面说好的事不记得了。
2. **漂移**：风格、规矩慢慢走样，没人发现。
3. **同一个错，纠正十次还会再犯**：这是最让人崩溃的一个。你每次都改「这一句回复」，下一次它又来。

根因：纠错只发生在**那一句回复**上，没有进入**系统**。所以这里的核心原则只有一条：

> **用户要求重写一条回复时，必须同时更新系统，让同类问题不再出现。只改这一条回复，不算完成。**

## 架构（模型在中间，其余全在模型外面，全是文件和脚本）

```mermaid
flowchart LR
  U["用户消息"] --> P["回合准备<br/>一次性 turn token"]
  P --> B["Brief 生成"]
  MEM[("记忆层<br/>向量索引：观察 / 反思 / 教训")] --> B
  LES[("纠错台账<br/>lessons.jsonl")] --> B
  B --> D["模型起草"]
  D --> V{"发送前拦截<br/>PreSendGate"}
  V -- 命中规则 --> D
  V -- 通过 --> S["发送并记录<br/>sent.jsonl / 记忆"]
  S --> PAT["巡检 Patrol<br/>复查已发送内容"]
  S --> J["逐轮评分"]
  J -- 低分 --> CAP
  U -- 用户纠错 --> CAP["纠错捕获<br/>相似度去重"]
  PAT -- 漏网 / 无效规则 --> CAP
  CAP --> LES
  LES -- 规则落点 --> V
  LES -- 回归用例 --> REG["回归 Regression<br/>坏样本必须判不过"]
  EXT["外部模型复查"] -. 只给提案 .-> SM["safe_merge<br/>备份 / 编译 / 注册表校验 / dry-run"]
  SM -.-> LES
```

## 核心：纠错 → 规则的闭环

一次纠正，同时落在**五个地方**，任何一层失效，其他层仍能发现：

| # | 落点 | 模块 | 作用 |
|---|------|------|------|
| 1 | 每轮 Brief | `memory.py` | 教训和普通记忆在同一个向量索引里，按情境检索放进素材 |
| 2 | 一致性检测 | `gate.py` | 正则 + 语义探针（改个说法也能抓住） |
| 3 | 发送前拦截 | `gate.py` / `agent.py` | 命中规则就退回重写，有限次重试 |
| 4 | 每日巡检 | `patrol.py` | 事后重读日志，不信任拦截层 |
| 5 | 回归用例 | `regression.py` | 把违规写成「必须判不过」的样本，规则被改松立刻红 |

再加一层**有效性追踪**：规则生效之后，同类违规的检测数还在上升，就判为无效，升级成机制层修复，而不是继续加提示词。

台账不会被撑爆：草稿 14 天无人确认自动搁置（不删除）、每周只摆 3 条让用户留或丢、合并同类、退役不删除。

详见 [docs/correction-loop.md](docs/correction-loop.md)。

## 快速开始

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest                                  # 全部离线通过，不下载任何模型
python examples/soothing_template_demo.py
```

演示会走完一条完整的线：Agent 习惯用「深呼吸，你很安全」这类安抚模板开头 → 用户说别再这样 →
这一句话变成一条规则 → 下一次同样的草稿被拦截并重写 → 回归与巡检都能看到它。

```python
from self_correcting_agent.agent import DemoAgent

agent = DemoAgent("./.sca", draft_fn=my_llm_call)   # my_llm_call(user_msg, brief, feedback) -> str
agent.correct(
    "stop replying with generic comfort templates",
    wrong="opens with a generic comfort template",
    right="respond to the specific thing the user just said",
    patterns=[r"deep breath", r"you('re| are) safe"],
    bad_examples=["Take a deep breath, you are safe."],
)
result = agent.respond("my build keeps failing")      # blocked drafts are retried with feedback
```

命令行（`sca --dir .sca ...`）：`add` / `list` / `activate` / `gate` / `regress` / `patrol` / `maintain`。
`sca add --dry-run` 只打印一行台账，不写文件，适合现场演示。

## 目录

```
src/self_correcting_agent/
  ledger.py       追加式台账 + 状态机 + 有效性追踪
  capture.py      纠错捕获（二元词 Dice 相似度 ≥ 0.45 去重；低分 < 0.62 自动起草稿）
  memory.py       检索打分 0.45 相关 + 0.30 新近(72h 半衰) + 0.25 重要，MMR 去重
  embedding.py    离线 hashing 嵌入；可选 MiniLM（384 维）
  gate.py         发送前拦截（正则 + 语义探针 cos ≥ 0.58 + 自定义检查）
  turn_guard.py   一次性 turn token：一戳只能发一次
  patrol.py       巡检、健康分、巡检自身的断档检测
  regression.py   由台账编译回归用例
  review.py       外部复查：打包 + 受保护注册表 + safe_merge
  agent.py        中性演示 Agent
  cli.py          sca 命令行
docs/             架构、纠错闭环、外部复查、讲稿、教训
DECISIONS.md      收录什么、排除什么、为什么
tests/            pytest，离线
```

## 诚实的边界

这套东西来自**一个用户、约 68 天**的真实使用，不是大规模评测。评分器是启发式 + 向量相似度，不是 LLM 评审；
检测器大多是正则和相似度，会漏也会误报；巡检分数不等于质量。参考系统里「回归 334/334」是巡检设定中的数字，整理本仓库时**没有重跑**。
详见 [docs/lessons.md](docs/lessons.md)。

## 文档

- [docs/architecture.md](docs/architecture.md)：分层与每层的机制
- [docs/correction-loop.md](docs/correction-loop.md)：纠错闭环（重点）
- [docs/external-review.md](docs/external-review.md)：打包给另一个模型复查，并安全并回
- [docs/talk-outline.md](docs/talk-outline.md)：8–10 分钟版与 4 分钟闪电版讲稿
- [docs/lessons.md](docs/lessons.md)：踩过的坑与诚实的限制
- [DECISIONS.md](DECISIONS.md)：收录与排除的决定

## 许可证 / License

本项目以 [MIT 许可证](LICENSE) 发布，Copyright (c) 2026 DropNowOfficial。
软件按「原样」（as is）提供，不附带任何形式的担保，详见 LICENSE。
*Provided "as is", without warranty of any kind, as stated in the MIT License.*

可选依赖及模型的许可证见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)（模型权重不随仓库分发）。

- [CONTRIBUTING.md](CONTRIBUTING.md)：如何参与贡献
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)：行为准则
- [SECURITY.md](SECURITY.md)：安全问题请私下报告
- [CHANGELOG.md](CHANGELOG.md)：变更记录
