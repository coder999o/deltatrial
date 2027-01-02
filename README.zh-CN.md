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

要保存测量结果，请直接从下面的命令开始。只想看结果时，单独运行 `python3 -m deltatrial demo` 即可。
两种方式都只用 Python 标准库。

## 保存并复核同一次演示

示例处理 100 个账户的 10,000 笔模拟交易。错误版本把余额记到了下一个账户，
交易笔数、账户数和总额都没变。独立参考算法通过排序分组计算每个账户的余额。

请使用尚不存在的目录。第一条命令显示两行摘要，保存两种方案的测量结果。退出码 0 表示演示完成。
第二条命令读取 **wrong** 的记录并打印报告。由于余额有误，预期判定为 **REJECTED**，退出码为 1。

```sh
python3 -m deltatrial demo --out .trials &&
python3 -m deltatrial report .trials/wrong
```

如果采集失败，报告命令不会运行。如果 `.trials` 已存在，请换个新目录名，
同时替换后续命令中的 `.trials`。

即使报告的 **Speed target** 一栏显示 **Met**，**Correct** 一栏也会显示 **Fail**。
报告指出输出摘要不符。要看具体错账，请查看[示例说明](examples/batch-processing/)。
账户 0 的余额应为 −2,385 分，错误版本却算出了 1,372 分。

采集成功后，复核同一次演示中按账户一次聚合的 **indexed** 方案。
下面的命令只读取已保存的文件。对照开头的两行摘要，检查判定是否一致。

```sh
python3 -m deltatrial report .trials/indexed
```

先对比[两批测量的耗时中位数](docs/decision-rules.md#compare-elapsed-times-across-batches)。
两种实现可能同时变慢，而节省的百分比保持不变。
再看 **Initial**（初测）和 **Confirmation**（复验）下的每一对测量。
只有余额全部正确且两批中每对耗时都至少降低 20%，才能获得 **VERIFIED**。
运行时长取决于本机环境。如果四舍五入后的百分比看起来刚好达标，实际却没通过，
报告会显示[还差多少纳秒](docs/decision-rules.md#read-a-rounded-percentage)。

| 判定 | 含义 |
| --- | --- |
| INVALID | 输入或对比条件无效，包括基线与参考结果不符 |
| REJECTED | 候选的处理笔数或结果不符 |
| BELOW_THRESHOLD | 初测每一对都没达到门槛 |
| INCONCLUSIVE | 缺少数据、初测部分达标或复验未能重复收益 |
| ELIGIBLE | 初测通过，仍需重新测量两版 |
| VERIFIED | 两批数据均符合正确性和耗时要求 |

第一次试用时，你能从报告中看出 **wrong** 为什么被拒绝吗？
欢迎[反馈试用体验](CONTRIBUTING.md#first-run-feedback)，无需上传任何文件。

## 复核已有证据

向提交者索取两份 JSON 文件、代码版本和[采集说明](docs/experiment-format.md#what-to-share-with-a-reviewer)。
在可信的 DeltaTrial 副本中运行命令，将示例路径替换为包含 `plan.json` 和 `evidence.json` 的目录。
如需使用其他文件名，可改用 `--plan PATH --evidence PATH`。

```sh
python3 -m deltatrial verify .trials/indexed
```

命令返回 JSON。退出码 0 表示通过，1 表示有结论但未通过，2 表示参数或输入无效。
工具只能核对提交的数据。评审者仍需检查参考答案、采集过程和环境，判断数据是否可信。
结论只覆盖本次实验，不能直接推断生产收益。

如果你已评审过初测，请保留自己的副本。收到复验结果后，给 `verify` 或 `report`
加上 [`--initial DIR`](docs/decision-rules.md#compare-with-a-saved-first-batch)，
逐条核对初测记录。即使实验计划相同，初测耗时也可能被替换。

## 接入自己的 Python 函数

在仓库根目录运行[事件去重示例](examples/compare_events.py)。它处理 2,000 条事件，
检查 200 个不同的 ID 是否保留首次出现的顺序。每次采集请使用新目录。

```sh
mkdir -p .trials &&
python3 -m examples.compare_events --out .trials/events &&
python3 -m deltatrial report .trials/events
```

### 在自己的项目中分两次采集

激活目标项目的虚拟环境，在可信的 DeltaTrial 仓库根目录运行一次
`python3 -m pip install .`。安装构建工具时可能需要联网。
只需把 [compare_events.py](examples/compare_events.py) 复制到目标项目。
保持虚拟环境激活，进入脚本所在目录，接下来的命令都在这里运行。
每次采集都要指定尚不存在的输出目录。

```sh
python3 compare_events.py --initial-only --out first --max-calls 12 &&
python3 -m deltatrial report first
```

先看报告里的判定。**ELIGIBLE** 的退出码为 1，表示初测通过，仍需复验。
只有看到 **ELIGIBLE** 才继续。保留 `first` 目录，两次采集之间
[不要修改脚本](docs/collect.md#check-the-source-before-confirmation)。

```sh
python3 compare_events.py --confirm-from first --out combined --max-calls 12 &&
python3 -m deltatrial report combined --initial first
```

每批[需要调用 12 次](docs/collect.md#limit-workload-calls)，包含两种实现的预热和正式测量。
预算不足时，脚本在预热前退出，退出码为 2，不创建输出目录。
最终报告会核对合并结果中的初测记录与原始副本是否一致。若不一致，保留两个目录，先查明原因。

在同一目录运行 `python3 compare_events.py --reverse --diagnose`，可以用模拟数据复现顺序错误。
这条命令会重新调用一次错误版本，不计时，退出码为 1。它会打印首个差异的位置和数值，
即索引 0 处预期为 11，实际为 174。处理私有数据时，请改用
[只返回字节位置的诊断方法](docs/collect.md#find-a-difference-in-your-own-output)。

### 换成自己的任务

一起替换输入、独立参考答案、编码器和两个被测函数。
每个函数都要返回实际处理的记录数和完整输出。开始新实验前，更新实验计划中的版本标识、
计时范围和耗时目标。已有基准脚本时，可以直接[复用采集参数](docs/collect.md#run-your-script-in-stages)。
如果脚本从另一个模块导入被测函数，可以[同时记录两份源码的摘要](docs/collect.md#track-more-than-one-source-file)，
以便在复验前发现改动。

输入文件较大时，可以[分块读取文件来生成实验计划](docs/collect.md#read-a-large-input-in-chunks)，
无需把整个文件读入内存。结果较大时，可以[分块编码参考结果和实测输出](docs/collect.md#encode-large-results-in-chunks)，
避免在内存中再保留一份完整的序列化结果。

若已有测量结果，也可以按[数据格式](docs/experiment-format.md)准备证据，无需重跑。

## 让 Codex 评审结果

在可信的项目目录中直接引用仓库内的指令即可，无需覆盖个人 Skill。

```text
请按 skills/deltatrial/SKILL.md 复核 .trials/indexed/plan.json 和
.trials/indexed/evidence.json。现有证据支持哪些结论？合并前还需检查什么？
仅评审，不重新运行基准测试。
```

由 [@coder999o](https://github.com/coder999o) 维护，采用 [Apache-2.0](LICENSE) 许可证。
