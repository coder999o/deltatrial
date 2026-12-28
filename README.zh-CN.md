# DeltaTrial

**一段代码跑得更快，总金额也对，却把钱记到了别人的账户上。你会合并它吗？**

DeltaTrial 用独立参考答案核对记录数和完整输出摘要，再用两批配对测量验证耗时变化。
评审者拿到实验计划和观测记录，就能在自己的可信副本中复算结论，无需运行贡献者的代码。

[English](README.md) · [决策规则](docs/decision-rules.md) · [数据格式](docs/experiment-format.md) · [Codex Skill](skills/deltatrial/SKILL.md)

## 一条命令运行离线演示

需要 Python 3.11 或更新版本和兼容 POSIX 的 shell。如果你已有可信的项目副本，直接进入仓库根目录。首次使用可先克隆仓库。

```sh
git clone https://github.com/coder999o/deltatrial.git && cd deltatrial
```

```sh
python3 -m deltatrial demo
```

比较结果中的两行。**wrong** 即使更快，也会因错账被判为 **REJECTED**。
**indexed** 需要余额全部正确且每对耗时至少降低 20%，才能获得 **VERIFIED**。
演示只用 Python 标准库，在本机实测后自动清理临时文件。退出码 0 表示演示完成。

## 保留证据以便复核

每次采集请使用新目录。采集失败时，下面的命令会停止，避免读到旧结果。

示例处理 100 个账户的 10,000 笔模拟交易。错误版本把余额记到了下一个账户，
交易笔数、账户数和总额都没变。独立参考算法通过排序分组计算每个账户的余额。报告能指出哪次测量的摘要有误，
具体错在哪个账户可查看[示例说明](examples/batch-processing/)。

```sh
mkdir -p .trials &&
python3 examples/batch-processing/collect.py --candidate wrong --out .trials/wrong &&
python3 -m deltatrial report --plan .trials/wrong/plan.json --evidence .trials/wrong/evidence.json
```

预期结果是 **REJECTED**，退出码为 1。即使速度一栏显示 **Met**，正确性一栏也会显示 **Fail**。
例如，账户 0 的余额应为 −2,385 分，错误版本却算出了 1,372 分。

接下来换成按账户一次聚合的正确实现。

```sh
python3 examples/batch-processing/collect.py --candidate indexed --out .trials/indexed &&
python3 -m deltatrial report --plan .trials/indexed/plan.json --evidence .trials/indexed/evidence.json
```

每一行对应一对测量。示例要求初测和复验的每一对都至少节省 20% 耗时。
运行时长取决于本机环境。

| 判定 | 含义 |
| --- | --- |
| INVALID | 输入或对比条件无效，包括基线与参考结果不符 |
| REJECTED | 候选的处理笔数或结果不符 |
| BELOW_THRESHOLD | 初测每一对都没达到门槛 |
| INCONCLUSIVE | 缺少数据、初测部分达标或复验未能重复收益 |
| ELIGIBLE | 初测通过，仍需重新测量两版 |
| VERIFIED | 两批数据均符合正确性和耗时要求 |

## 复核已有证据

向提交者索取两份 JSON 文件、代码版本和[采集说明](docs/experiment-format.md#what-to-share-with-a-reviewer)。
在可信的 DeltaTrial 副本中运行命令，将示例路径替换为收到的文件路径。

```sh
python3 -m deltatrial verify --plan .trials/indexed/plan.json --evidence .trials/indexed/evidence.json
```

命令返回 JSON。退出码 0 表示通过，1 表示有结论但未通过，2 表示参数或输入无效。
工具只能核对提交的数据。评审者仍需检查参考答案、采集过程和环境，判断数据是否可信。
结论只覆盖本次实验，不能直接推断生产收益。

## 接入自己的 Python 函数

准备独立参考答案和实验计划。两个受信任的本地函数分别返回实际处理的记录数和计算完成的结果。
采集器只对函数调用计时，随后编码输出并生成摘要。用 `report` 或 `verify` 复核生成的两份文件。

```python
from deltatrial.collect import collect

collect(plan, baseline=scan, candidate=indexed, encode=encode, out="trial-1")
```

[完整示例](docs/collect.md)演示如何验证事件去重后的顺序和处理数量。每次采集需要一个新目录。
如需先评审初测结果，可用 `initial_only=True`。初测判为 `ELIGIBLE` 后，
通过 [`confirm_from`](docs/collect.md#confirm-a-saved-first-batch) 指定初测目录，只运行复验。
新目录会保留两批数据，原始文件保持不变。

若已有测量结果，也可以按[数据格式](docs/experiment-format.md)准备证据，无需重跑。

## 让 Codex 评审结果

在可信的项目目录中直接引用仓库内的指令即可，无需覆盖个人 Skill。

```text
请按 skills/deltatrial/SKILL.md 复核 .trials/indexed/plan.json 和
.trials/indexed/evidence.json。现有证据支持哪些结论？合并前还需检查什么？
仅评审，不重新运行基准测试。
```

由 [@coder999o](https://github.com/coder999o) 维护，采用 [Apache-2.0](LICENSE) 许可证。
