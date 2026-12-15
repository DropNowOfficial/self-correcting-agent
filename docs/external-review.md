# 外部复查：打包给另一个模型，并安全并回

大改动不由主 Agent 自己一点点改。做法是：把系统**几乎不加工地**打成一个包，交给**另一个模型**做全面复查，
拿回来的只是**提案**，由主流程验证通过后才并入。代码在 `src/self_correcting_agent/review.py`。

为什么要另一个模型：自己评自己，会和自己的盲区一起错。另一个模型没有这段对话的历史包袱，更容易看出「这个机制其实在测什么」。

## 一、打包（outbound）

`build_bundle(root, out_tar, include=..., prompt=...)`：

- 原始文件几乎不加工地放进一个 tar.gz（参考系统的包约 2.0 MB：核心规则、计划、主清单、关键引擎模块、近几天原始对话、研究素材）。
  **不加工**是故意的：越多人工摘要，越多把你的结论偷偷塞给复查者。
- **永远不进包**：密钥与环境变量、实时状态、备份文件、数据库与向量索引、视频二进制。
  这是文件名规则；另外还会扫描文本内容里的密钥形态（`sk-`、`ghp_`、`AIza`、私钥头、`password=...`），默认**一发现就拒绝打包**。
- 生成 `MANIFEST.json`：每个文件的 sha256 和大小，以及被跳过的文件列表，方便对账。

## 二、提示词结构（先硬约束，再把问题改写成测量项目）

`render_prompt(...)` 的骨架，顺序是有意的：

1. **硬约束**放最前：只给提案；不许部署；不许删除受保护规则；改代码必须写明目标文件并附备份和验证步骤。
2. **用大白话描述问题**，并附上**从自己日志里量出来的比例**，而不是形容词。
3. **把「调一调」改写成一个测量项目**（sharpen）：编码表、标注者一致性（κ）、留出集、盲测成对比较。
4. **用领域术语重述问题**（reframe）：把土话翻译成相邻学科已有的名字，复查者就能调用那个领域现成的方法。
5. **交付物清单，全部是文件**：编码表、一致性报告、两边比率表、补空表格、调参建议、评分原型脚本、改写样例。

## 三、并回（inbound）：`safe_merge`

```
拒绝受保护/越界路径
  → 受保护注册表 verify（并回前必须是 OK）
  → 暂存并 py_compile
  → dry-run（默认只到这里，什么都不写）
  → 对被改文件留 .bak-<tag> 备份
  → 应用
  → 注册表再次 verify
  → post_check（你自己的冒烟测试 / 回归）
  → 任何一步失败：从备份整体回滚
```

### 受保护注册表（ProtectedRegistry）

一份**只能追加**的规则清单：每行记录文本的 sha256 和一条哈希链，`seal()` 把（行数，链头）写到旁边。
之后只要有人删了某一行、改弱了某一行、或者把整份文件截短，`verify()` 就失败；并回前后各验一次。
所以复查者无法通过「顺手优化」把你最重要的几条底线悄悄改弱。参考系统里这份注册表是 69 行，并回的硬性条件之一就是 verify 仍是 OK 69。

## 四、留痕

- 每次改文件前留 `.bak-<标签>` 备份，标签里写明是哪一轮复查。参考系统里带复查标签的引擎备份有 35 个（分两轮：15 + 20），技能目录另有 4 个。
- 每个模块的 docstring 开头记录「驱动这个模块的用户原话」，将来能回答「这条为什么存在」。
- 已知缺口：复查者**返回的成品**没有集中归档目录；可追溯的只有备份文件和各模块 docstring。下次应该先建归档目录。

## 五、另一种复查：影子对比

新的决策模块**并行跑、不影响实际回复**，每天出报告对照新旧决策。参考系统里记录了 364 条，18 份日报共 35 个可判断的轮次，
25 个一致，一致率 71%。样本很小，大量轮次是「普通跟随」无法判断，所以只能说有参考价值，不够做决定，也**没有据此替用户做接入决定**。

## 六、评分的三层

| 层 | 做法 | 状态 |
|----|------|------|
| 1 | 启发式 + 向量相似度，每轮都跑 | 在用 |
| 2 | 生成评审提示词交给大模型，把分数、教训、权重写回 | 在用（半自动） |
| 3 | 本机直接调用大模型评审 | 代码里写明「未接入」 |

## 七、本仓库里怎么试

```python
from self_correcting_agent.review import build_bundle, render_prompt, ProtectedRegistry, safe_merge

meta = build_bundle("my_system/", "review.tar.gz",
                    prompt=render_prompt(hard_constraints=["proposals only", "never edit protected rules"],
                                         problem="The agent repeats corrected mistakes...",
                                         measurements=["share of replies repeating a corrected error: ..."],
                                         deliverables=["coding table", "agreement report"]))

reg = ProtectedRegistry("my_system/protected.jsonl"); reg.seal()
report = safe_merge({"engine/gate_rules.py": new_source}, "my_system/", registry=reg, dry_run=True)
```

本仓库**不调用任何外部模型 API**，复查者是谁由你决定。
