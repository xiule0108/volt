# 证明与实验范围 · Verification scope and trust base

[中文首页](../README.zh-CN.md) · [English](../README.md) · [复现 / Reproduce](reproduce.md)

## 在哪里检查 · Where each check runs

| 对象 / Object | 检查方式 / Check | 证据 / Evidence |
|---|---|---|
| 构建产物 / Executable | 校验构建动作、版本与 SHA-256。Match the exact artifact to the proof target. | [Source hashes](../evidence/sources.sha256) · [Proof build actions](../evidence/actions.json) |
| 已编译支路的有序端点 / Ordered branch endpoints | 对合法行，返回且仅返回该行的发送、接收两列，均在母线范围内。For a valid row the lookup returns exactly that ordered pair. | [Contract](../specs/Lib.antt) · [Implementation](../src/verified.rt#L287-L300) |
| 运行时设备映射 / Runtime mapping | 对照建表时另外保留的有序端点。Compare with the pair retained at construction. | [Call and formatting](../src/cli.rt#L549-L565) |
| 报表栏位与数值 / Fields and values | 对照独立实现和解析解。Cross-check device currents, dispatch, residuals and reported values. | [Mutations](../evidence/mutations.jsonl) · [Numerical checks](../validation/verify.py) |
| 宿主及工具 / Host integration | 保存计算输入、逐行输出、异常和计时。Check the original data, individual outputs, failures and timing records. | [Scope](inputs.md) · [范围](inputs.zh-CN.md) |

## 信任基础

RC6 的程序入口为 [main](../src/main.rt)，标为 `unconfined`。发布的 `//:volt_proved` 对应目标文件为 745,968 字节。可用 `sha256sum adapters/volt` 对照以下摘要，再检查构建记录中的同名发布动作和证明动作。构建记录用于复核产物来源，重新验证证明需要按复现步骤执行构建。

```text
c25abf04439e04a6e71af216f9bfee3a79c7e65847f2530c85080afe8f6db9ed
```

证明依赖 AnTT 的内核、展开器、缓存、Rattle 前端到 MIR 的转换、规约和程序逻辑的定义、标准库契约、x86-64 Linux 机器模型与实际软硬件环境的对应关系，以及构建环境的完整性。所用[编译器构建记录](../notices/compiler-build.txt)来自第三方预编译发行。固定摘要可以复核实际使用的字节。上游将工具链标记为研究预览，详见 [项目说明](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56)和[可信基础](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md)。

工程师还需核对输入单位、设备模型、限值完整性、是否收敛以及最终报表的列名和数值。电压、潮流、KKT 残差、储能轨迹、求解时间和内存由实验衡量。交流最优潮流按数值一阶条件复核。限值缺失、解列、求解失败和实际越限需要分开处置。适用环境为可信输入、本地离线研究和交叉检查。运行控制与交易结算由各自的业务系统和责任人决定。

## Trust base

The [entry point](../src/main.rt) is marked `unconfined`. Match the 745,968-byte executable against the digest above and the publication action for `//:volt_proved`. Receipts record a build. Rechecking the theorem requires a proof build. Trust includes the AnTT kernel, elaborator, cache and interface, front-end translation into MIR, semantics and theorem statements, standard library contracts, correspondence between the machine model and the target, and the build environment. The [compiler record](../notices/compiler-build.txt) identifies a third-party prebuilt compiler. Consult the pinned [upstream trust model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md).

Review input units, equipment assumptions, missing limits, solution status and final field mapping independently. Electrical values, first-order AC optimality conditions, storage trajectories, timing and resource use have empirical checks. One deliberate output mutation passed the build and execution and changed receiving current by 0.271085 kA. Use the preview for trusted, offline studies. Operation and settlement remain decisions for the responsible systems and people.
