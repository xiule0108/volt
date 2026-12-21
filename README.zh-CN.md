# VOLT 0.2.0-rc6-preview · 研究预览版

[English](README.md) · [安装与复现](docs/reproduce.md) · [输入与单位](docs/inputs.zh-CN.md) · [Rattle 实证笔记](https://github.com/xiule0108/rattle-field-notes/blob/v0.2.0-rc6-preview/README.zh-CN.md)

## 从哪里开始

VOLT 接收工程师已有的网架和计划，复算潮流、定位越限设备，并在指定模型下核对调度结果。适合可信输入、离线研究和教学复现。内核为 Linux x86-64 单文件，使用 AVX2 和 FMA。发电调度指令和结算由相应业务系统负责。

[下载 RC6 安装包与校验值](https://github.com/xiule0108/volt/releases/tag/v0.2.0-rc6-preview) · [先跑两个示例](docs/try.md) · [证明范围](docs/verification.md) · [数据来源与引用](ATTRIBUTION.md)

| 手头已有的模型 | 可以先做的事 | 返回结果 |
|---|---|---|
| pandapower 设备台账 | 调用 `pandapower_study(net)` | 母线、设备原编号和两端电流，缺限值单列 |
| MATPOWER 算例 | 调用 `volt_study` 或 `volt_check_dispatch` | 交流潮流、同价直流分配或已下达计划复核 |
| PyPSA 发电及储能计划 | 调用 `Replay.run(n)` | 每小时最低电压、最高负载率、越限判断和线路名 |

## 固定计划回放能快多少

在一台 AMD EPYC 9V45 原生 Linux x86-64 运行器上绑定一个逻辑 CPU，使用 PyPSA 1.2.4 和同一份合成计划。PyPSA 的 `n.pf` 生成逐时潮流表，再提取告警。VOLT 常驻进程按批处理，直接返回同样的告警摘要。两侧交付相同的四个摘要字段，中间输出量有差异。优化计划、建连、首次调用、逐母线审计和导出单独计时。每组后续 5 对交替调用，先算每对倍数再取中位数。

| 合成网母线 | 小时 | PyPSA 中位数 | VOLT 中位数 | 配对中位数 |
|---:|---:|---:|---:|---:|
| 100 | 168 | 1,032.78 ms | 7.99 ms | 131.63× |
| 100 | 24 | 263.62 ms | 3.77 ms | 69.85× |
| 2 | 24 | 229.30 ms | 2.04 ms | 112.16× |
| 2 | 168 | 944.93 ms | 2.37 ms | 399.81× |
| 2 | 8,760 | 42,528.09 ms | 16.68 ms | 2,549.55× |

100 母线模型为 99 条线路的星形网，168 小时首次回放 14.82 ms，建立连接另用 0.68 ms。全年一行只有两母线和一条线。五组共 9,144 个合成时点，逐时越限判断与线路名单一致，抽出的全年两母线场景有 6,338 小时过载。[运行环境](evidence/preview/host.txt) · [逐对原始数据](evidence/preview/pairs.jsonl) · [逐时对照](evidence/preview) · [独立复算](validation/preview/verify.py)

**跨时段储能优化单独测量。** Python 直接组装稀疏模型，HiGHS 1.16.1 求解，Rattle 负责储能系数和能量复核。100 和 1,000 母线分别设置固定及随时间变化的报价。168 小时的四个合成场景各测一对，耗时比 4.56–7.68 倍，成本和可行性均达到试验阈值。固定报价下的单项荷电量最大差分别为 16 和 20 MWh。两套随时间变化的报价下最大差均小于 10⁻⁶ MWh。[储能记录](evidence/preview/storage.jsonl)

**断线、短路和设备定位。** 1,354 母线 PEGASE 的 1,991 个支路退出场景中，1,428 个收敛，561 个解列，2 个求解失败。收敛后还要单独查限值。4,096 节点合成网的三相故障电流与两条 pandapower 路径的最大差为 1.20×10⁻¹¹ kA。MCP 本地脚本调用 8 个工具组成的服务，完成 29 次请求，覆盖修改、撤回、输入错误和 8,760 步复核。[断线](evidence/batch.jsonl) · [短路](evidence/fault.jsonl) · [MCP 协议](evidence/preview/mcp.json)

## 工程师等一次计算要多久

三个宿主分别为 AMD EPYC 9V74、Intel Xeon Platinum 8573C、Intel Xeon 6975P-C。每台机器分别比较 pandapower 3.5.6、RC5 和 RC6，三者使用相同网络的独立副本，依赖与 Numba 已预热。每次调用包含台账换算、求解、检查和结果表写回。VOLT 还计入子进程和管道。每个组合计时 18 组，六种调用顺序各出现三次。每组用 pandapower 耗时除以 VOLT 耗时，表中给出三台机器各自中位数的范围。

![配电网单次调用提速范围](docs/feeders.zh-CN.svg)

| 原台账 | 母线 | RC5 相对 pandapower | RC6 相对 pandapower | RC6 快于 pandapower |
|---|---:|---:|---:|---:|
| simple_four_bus_system | 4 | 0.81–0.84× | 3.14–3.34× | 54/54 |
| create_cigre_network_mv | 15 | 0.83–0.88× | 3.14–3.33× | 54/54 |
| mv_oberrhein | 179 | 0.60–0.64× | 1.64–1.87× | 52/54 |

原台账合计 160/162 组更快。另有 162 组改变负荷和首条线路长度，161 组更快。[AMD 记录](evidence/native1/feeders.jsonl) · [Intel 8573C 记录](evidence/native2/feeders.jsonl) · [Intel 6975P-C 记录](evidence/native3/feeders.jsonl)。沿用 RC5 的同网对象五组交替计时，三张网分别为 **3.52–3.93×、3.54–3.89×、1.86–1.95×**。两种计时分开汇总。

**时间省在台账准备。** 在 EPYC 上，179 节点网 RC5 准备阶段的中位数为 20.81 ms，已含 5.12 ms 的通用转换。单独测出的两次求解进程及通信合计中位数从 4.40 ms 到 4.35 ms。RC6 直接读取适用的表列，按开关状态保留开路端，按变压器相移初始化两个供电分区。每次重建并独立核算两端电流和功率。完整调用中位数从 28.66 ms 降到 10.49 ms，同机 pandapower 为 17.16 ms。母线缺电压限值时保留 `LIMITS_INCOMPLETE`。

**个别调用仍有停顿。** 第四次独立实验在 179 节点网记录 [Python 垃圾回收事件](https://docs.python.org/3.12/library/gc.html#gc.callbacks)。保持默认设置，RC6 在新副本组快 179/180 次，在同一对象逐次调整负荷组快 178/180 次。最慢两次包含约 139.49 和 137.24 ms 的第 2 代回收。首三轮的慢样本保留在原始数据里，回收事件仅在[第四轮](evidence/native4/latency.jsonl)观测。

| RC6 单次耗时 | 中位数 | P95 | P99 | 最大值 |
|---|---:|---:|---:|---:|
| 新副本 | 9.52 ms | 10.84 ms | 15.13 ms | 151.01 ms |
| 同对象、改变负荷 | 9.16 ms | 10.17 ms | 18.81 ms | 147.18 ms |

**精度边界。** 原网计时沿用 pandapower 的 10⁻⁹ MVA 与 VOLT 的 10⁻¹⁰ pu 阈值。4 节点附加场景取负荷 0.92 倍、首线长度 1.0008 倍，原设置相角最大差 1.153×10⁻⁷ 度，超过 10⁻⁷ 度线。该网基准为 1 MVA，保持 VOLT 阈值，pandapower 改为 10⁻¹⁰ MVA 后由三次迭代增到四次，差值为 2.84×10⁻¹⁴ 度。改动台账的计时统一使用该数值阈值。详见[九组容差对照](evidence/native3/tolerance.jsonl)和[额外 72 个扰动、23 个边界检查](evidence/native3/controls.jsonl)。

## 为什么一台机组会差上千兆瓦

在 [MATPOWER 的直流模型](https://matpower.app/manual/matpower/StandardDCOPF.html)中，本例 1,991 条支路的两端有功互相抵消。1,354 个节点的负荷与固定并联消耗确定了总发电量。260 台在线机组的线性报价都为 1，二次项和常数项均为 0。因此满足原约束的多组出力拥有相同总成本 73,059.67。单独将 MIPS 四个收敛容差由 10⁻¹⁰ 调到 10⁻⁹，逐机最大差已达 1,071.52 MW，总成本差仅 4.07×10⁻¹⁰。

![母线 4231 上第 126 行机组的有功出力](docs/dispatch.zh-CN.svg)

- **沿用双方各自的分配方式**，RC5 与原 MIPS 的最大差为 1,245.50 MW，RC6 为 1,285.00 MW，增大 39.50 MW。原报价的逐机复现仍超出 0.01 MW 门槛。最大差位于台账第 126 行，母线 4231。原 MIPS 输出 1,352.92 MW，RC6 输出 2,637.92 MW。
- **双方统一为同成本下尽量少改原计划**，最小化 Σ(Pᵢ−PGᵢ)²。RC6 在原可行域内用活跃约束求解，必要时回到完整二次规划，再以原报价核算价格与成本。MATPOWER 用原输入独立重算同一目标。260 台机组最大差 **1.33×10⁻⁸ MW**，1,991 条支路最大差 7.40×10⁻⁹ MW。相对 RC5，出力调整平方和从 98,258.38 降到 32,879.17 MW²，下降 66.54%。该规则仅适用于所有在线机组完全同价的线性无损直流问题。
- **复核已下达计划**，用 [volt_check_dispatch](adapters/volt_check_dispatch.m) 检查原始行号下的出力。给定已求得的 MIPS 计划，最大改动 2.50×10⁻¹² MW。人为多发 1 MW 时报告总量偏差。再做等量置换，准确定位第 85 行、母线 2934 的机组超上限 10 MW。候选修正另行返回。此项只测计划保持和排错。

| 统一规则，每机 12 组 | MATPOWER 中位耗时 | RC6 中位耗时 | 配对提速中位数 |
|---|---:|---:|---:|
| [Xeon 8573C](evidence/native2/ties.jsonl) | 270.42 ms | 59.10 ms | 4.59× |
| [Xeon 6975P-C](evidence/native3/ties.jsonl) | 197.61 ms | 43.37 ms | 4.66× |

MATPOWER 8.1 使用 GNU Octave 7.3.0 和 MIPS。统一规则的计时比较各自的一次求解，另行计算原报价经济价格作对照。RC5 在这两台机器的中位耗时为 58.50 和 43.00 ms，RC6 与其接近。扩展到 2,869 和 9,241 节点，逐机最大差分别为 0.001873、0.000744 MW，均小于 0.01 MW。原始交流最优潮流另列，[1,354 节点逐机差](evidence/native3/market.jsonl)为 0.050739 MW，仍超线。

**首轮失败也可复核。** [第一次原生运行](evidence/runs/native1-excerpt.txt)保留完整的配电网与原报价读数，同规则 MATPOWER 二次求解中止。第二轮[八档数值尺度对照](evidence/native2/scale.jsonl)复现了该失败，原倍率 100 的梯度条件值为 1.97×10⁻⁹。把二次目标写成标幺出力差的平方和的一半，倍率 1 的梯度条件值为 8.00×10⁻¹⁴。四项容差仍为 10⁻¹⁰。倍率 0.001 虽然收敛，逐机差达到 0.01732 MW。交付版固定使用倍率 1，第三轮按该实现重跑。

## 证明究竟拦住了什么

[有序端点规约](specs/Lib.antt)与[读取函数](src/verified.rt)双向约束了合法行和返回端点。四个故障版本分别读错列、读错行、对调两端、返回空值，均被证明构建拒绝。调用方绕开读取结果再覆盖索引时，建表时保存的端点触发 `DEVICE_ENDPOINTS`。只改最终序列化的电流字段仍可通过构建和执行，外部差分查出 0.271085 kA 的偏差。[12 个对照](evidence/mutations.jsonl)中 7 个在构建阶段发现，4 个在运行阶段发现，1 个由外部比对发现。此次定位到 VOLT 的业务规约缺口。

[机器码证明版](evidence/actions.json)为 745,968 字节，核心共 5,493 行 Rattle。常规版用于交叉检查。[14 组本地回归](evidence/checks.tsv)均通过。九张标准网 [13,992 个母线](evidence/per_bus)的最大电压幅值和相角差分别为 2.42×10⁻¹³ pu、2.22×10⁻¹¹ 度。另做了 [512 组双母线解析对照](evidence/stress_linear.jsonl)和 [128 组独立约束优化及倒序重算](evidence/dispatch.jsonl)。后者共 256 次逐机检查，最大差 7.30×10⁻⁶ MW。另有 4 组相近报价走常规优化路径。

[复算摘要](evidence/summary.json) · [运行收据](evidence/runs/receipts.json) · [Apache-2.0 许可](LICENSE)
