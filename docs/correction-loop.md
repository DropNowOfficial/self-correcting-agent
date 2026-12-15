# 纠错闭环（核心）

目标只有一个：**用户纠正过的错，不能再犯**，并且要**能测出**它有没有真的不再发生。

## 一条教训长什么样

台账是追加式 jsonl，每次状态变化追加一个完整快照，同 id 取最新，历史永远保留。

```json
{
  "id": 1,
  "date": "2026-01-05",
  "trigger": "normal_chat",
  "wrong": "opens with a generic comfort template instead of answering",
  "right": "respond to the specific thing the user just said; no stock reassurance",
  "scope": ["normal_chat"],
  "source": "user: stop replying with generic comfort templates",
  "status": "live",
  "patterns": ["deep breath", "you('re| are) safe"],
  "probes": ["Don't worry, everything is going to be fine, just relax."],
  "bad_examples": ["Take a deep breath, you are safe."],
  "good_examples": ["Which test fails first? Paste the error and I'll look."]
}
```

## 状态机

```mermaid
stateDiagram-v2
  [*] --> draft: 捕获
  draft --> live: activate（用户确认）
  draft --> shelved: 14 天无人确认 / 手动
  shelved --> draft: unshelve（重新计时）
  live --> retired: 过时
  live --> merged: 并入更宽的一条
  live --> shelved: 手动
```

没有删除这个动作。搁置、退役、合并都保留原行。

## 一、纠错从哪里进来（六条路径）

| 路径 | 机制 | 本仓库 |
|------|------|--------|
| 用户直接抱怨 | 先和已有教训做相似度比较，≥ 0.45 算已有（计数 +1），否则起一条草稿 | `Capture.from_complaint` |
| 夜间自检 | 扫当天对话和已发送日志，找反应单调、重复措辞、用户抱怨，自动起草稿 | `Capture.from_review_findings` |
| 批量挖掘 | 用正则扫历史里的抱怨句，按原话去重后入台账 | `Capture.mine` |
| 评分触发 | 单轮均分 < 0.62 时自动起一条草稿 | `Capture.from_low_score` |
| 巡检兜底 | 每条用户抱怨都必须有对应教训，漏了的补草稿 | `Patrol` 的 `complaint_gap` |
| 批量总结 | 把一批「哪里不对」整理成同一 schema 的教训 | 同 `Ledger.add` |

**去重的意义**：同一个抱怨说十遍，应该是一条教训的计数变成 10，而不是十条近似的教训把台账撑爆。
相似度用字符二元组的 Dice 系数，阈值 0.45：简单、可解释、不依赖模型。

## 二、规则落在五个地方

| 落点 | 怎么起作用 |
|------|-----------|
| 每轮 Brief | 教训进向量索引，按情境检索，本轮挑 3 条左右放进素材 |
| 一致性检测 | 正则 + 语义探针（阈值 0.58） |
| 发送前拦截 | 命中就退回重写 |
| 巡检检测器 | 每天重扫已发送内容 |
| 回归用例 | 坏样本必须判不过 |

> 同一个错被五六层各自独立地盯着。任何一层失效，其他层仍然能发现，这就是「不再复发」的来源。

## 三、一个脱敏例子：安抚套话

1. 用户：别再一上来就「深呼吸」「你很安全」这种模板，像客服。
2. `capture`：和已有教训比较，没有同类，起草稿；确认后 `activate`，开始计时。
3. `patterns` 抓住字面写法；`probes` 抓住换个说法的写法。
4. 下一次起草如果又以安抚模板开头：`gate.check` 不通过，违规说明和「应该怎么做」回给模型，重写。
5. `bad_examples` 编译成回归用例：以后谁把这条规则改松，回归立刻变红。
6. 巡检每天重扫已发送内容，确认没有漏网。

这条线完整可运行：`python examples/soothing_template_demo.py`，测试见 `tests/test_demo_and_cli.py`。

## 四、怎么知道规则真的起作用

规则生效后，按 7 天一个窗口数同类违规。**至少有两个窗口，且最近一个窗口比前一个多**，就判为无效（`Ledger.effectiveness`）。
无效规则**不应该再重写一遍提示词**，而应该升级成机制层修复提案：换检测器、加回归、改流程。

另有两条经验规则：

- 同一个问题在两个不同日期各出现一次，自动生成结构性修复提案。
- 把一条抱怨编译成「台账行 + 可执行断言」（参考系统里实现了 10 个类别），其余教训只靠 brief 提示和巡检，没有可执行断言，这是已知缺口。

## 五、台账怎么不被撑爆

- 草稿超过 14 天未确认，自动搁置（可恢复）：`Ledger.auto_shelve`
- 每周只摆 3 条待定教训让用户选「留」或「丢」，不回就继续搁置：`Ledger.weekly_review`
- 草稿卡住超过 3 天，巡检逐条列出
- 自动挖掘出来的教训常带样板式的「怎么做」，巡检单独检查，并要求人工改成具体做法（`template_lesson`）
- 合并同类、退役不删除

参考系统里 160 条教训只有 83 条在用，规则膨胀是真实发生过的，不是假想。

## 六、纪律

- 每次用户要求重写一条回复，必须**同时**更新系统阻止同类问题复发。
- 系统自己出错时，用一条明确的「带外更正」，不要把错误圆过去。
- 每次改文件前留一份带标签的备份，任何一次改动都能回滚。

## 诚实的限制

- 检测器大多是正则 + 相似度，会漏也会误报。
- 评分器是启发式，没有接入 LLM 评审。
- 没有可执行断言的教训，只有提示和巡检两层保护。
