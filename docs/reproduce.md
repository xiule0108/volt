# 复算与复现 · Reproduction

[中文](../README.zh-CN.md) · [English](../README.md)

## 离线复算 · Offline checks

下载或克隆同一标签的 [volt](https://github.com/xiule0108/volt/tree/v0.2.0-rc6-preview) 与 [rattle-field-notes](https://github.com/xiule0108/rattle-field-notes/tree/v0.2.0-rc6-preview)，并排放置为同名目录，进入 `volt`。Python 3.12 以上标准库可直接检查源文件、构建动作、实测输入、逐行结果和摘要。下面三条命令只读。重新实验时请另建工作副本。

Check out both repositories at `v0.2.0-rc6-preview` in sibling directories named `volt` and `rattle-field-notes`. From `volt`, use Python 3.12+ with the standard library. These checks read the archived files. Use a separate copy for new experiments.

```sh
python3 -B validation/verify.py
python3 -B validation/preview/verify.py
python3 -B ../rattle-field-notes/verify.py
```

## 安装与调用 · Installation and use

在 Linux x86-64、AVX2 和 FMA 环境中解压配套二进制包，进入解压目录。以下示例在单独虚拟环境中安装固定版本 pandapower 依赖，使用内含的证明版程序。已有兼容环境可以直接使用最后两条环境变量设置。

Extract the companion package on x86-64 Linux with AVX2 and FMA. From its root, install the pinned pandapower stack in a virtual environment or set the two environment variables in an existing compatible environment.

```sh
sha256sum -c SHA256SUMS
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements.lock
export VOLT_STUDY="$PWD/adapters/volt"
export PYTHONPATH="$PWD/adapters"
```

```python
import pandapower.networks as nw
from volt_pandapower import pandapower_study
n = nw.mv_oberrhein()
report = pandapower_study(n)
print(report['mode'], report['status'], report['islands'])
print(n.res_volt_equipment.nlargest(5, 'loading_percent'))
```

在已装 MATPOWER 8.1 的 Octave 中运行 `install_matpower`，回到二进制包根目录。把已下达的计划逐行填入原网架的 `gen(:,2)` 后调用 `volt_check_dispatch`。检查会保留原表，另返回最接近的可行计划。示例最后两行专门检查另一个程序已经求得的计划。

With MATPOWER 8.1 installed in Octave, return to the binary package directory. For issued schedules, supply MW in original generator row order. The check leaves the supplied case intact and returns a separate proposal. The last two lines explicitly use an existing solution.

```matlab
addpath(fullfile(pwd,'adapters'));
c = loadcase('case1354pegase');
opt = mpoption('verbose',0,'out.all',0,'opf.dc.solver','MIPS',...
    'mips.feastol',1e-10,'mips.gradtol',1e-10,'mips.comptol',1e-10,...
    'mips.costtol',1e-10,'mips.max_it',150,'opf.violation',1e-8);
[v,b] = volt_study(c,'dcopf');
q = volt_min_change(c,opt);
disp(max(abs(q.pg-b.gen(:,2))));
a = rundcopf(c,opt);
assert(a.success);
issued = c; issued.gen(:,2) = a.gen(:,2);
[check,proposal] = volt_check_dispatch(issued)
```

## 编译 · Build

[构建信任基础 / Build trust model](verification.md) · [第三方来源 / Credits](../ATTRIBUTION.md)

先保留一份干净的检出目录。构建和重跑用另一份工作副本，重跑会写入同名记录。Keep the original checkout intact. Reruns write new records in a separate working copy.

工具链和算例由固定版本与摘要绑定。宿主需 Docker、git、curl、zstd 和 shasum，首次准备需要网络。以下命令以源码仓库副本为工作目录。Rattle 的 `volt` 和 `volt_proved` 使用不同构建目标，测量只取后者。

From a fresh source checkout, fetch the pinned tools and cases using Docker, git, curl, zstd and shasum. The initial setup requires network access. The measurements use the proved target. A separate fast build supports byte-level regression checks.

```sh
bash docker/prepare.sh
VOLT_CONTAINER=volt-review6 VOLT_CACHE=volt-review6-cache bash docker/start.sh
docker exec volt-review6 bash docker/fetch-data.sh
docker exec volt-review6 bash validation/build.sh
docker exec volt-review6 bash validation/check.sh
docker exec volt-review6 python3 -Bu validation/mutations.py
docker exec -e PYTHONPATH=/work/adapters -e VOLT_STUDY=/work/evidence/volt volt-review6 python3 -Bu validation/dispatch_checks.py
```

## 原生复测 · Native benchmark

把两个版本的证明版程序分别放入工作副本的 `evidence/volt` 和 `out/volt-rc5`。二进制包中的对照程序在 `baseline/volt-rc5`。检查 `validation/stage_rc6.py` 的文件清单后，在原生 Linux x86-64、可用 Docker 的主机执行。脚本只创建本地目录，`host.sh` 下载固定摘要的 MATPOWER 8.1、构建环境并在断网容器内计时。

Put the RC6 and RC5 proved executables in `evidence/volt` and `out/volt-rc5` respectively. The companion archive includes the baseline at `baseline/volt-rc5`. The staging script prepares a local directory. On a native Linux x86-64 Docker host, the host script downloads MATPOWER 8.1 by digest, builds the image and measures with container networking disabled.

```sh
python3 -B validation/stage_rc6.py out/comparison
bash out/comparison/benchmarks/native/host.sh
python3 -B validation/stage_rc6.py out/latency out/volt-rc5 --tail
bash out/latency/benchmarks/native/host.sh
```

## 读数 · Fields

- [feeders.py](../validation/feeders.py) 中 `ns` 的三个键为 pandapower、RC5、RC6。计时只包含原台账到结果表，依赖预热和创建独立输入副本在计时外。每网每模式预热 1 组，六种顺序各 3 组。每组先除再取中位数。`profile` 属独立打点，`setup` 已含 `to_ppc`。另用 [pp_pairs.py](../validation/pp_pairs.py) 原样复跑历史 5 组交替调用。
- [ties.m](../validation/ties.m) 的 `ns` 顺序为原 MIPS、RC5、统一规则 MIPS、RC6。`pg` 各列为母线号、原始计划、原 MIPS、RC5、统一规则 MIPS、RC6、下限、上限，单位 MW。`flow` 各列为两端母线、统一规则 MIPS 与 RC6 发送功率、热限。热限为 0 时沿用模型的无限制含义。`price` 各列为母线号、原 MIPS 与 RC6 的经济价格。次级目标的对偶变量只用于优化检查。
- [feeders.py](../validation/feeders.py) times the public call from a supplied input through result tables. Imports, warm-up and independent input copies are outside the clock. Each mode has one warm-up and three repeats of all six orders. Report the median of within-pair ratios. Profiling is separate and setup includes conversion. [pp_pairs.py](../validation/pp_pairs.py) preserves the original five alternating calls.
- In [ties.m](../validation/ties.m) the four nanosecond timings are raw MIPS, RC5, matched MIPS and RC6. The PG columns are bus, input, raw MIPS, RC5, matched MIPS, RC6, minimum and maximum MW. The flow columns are sending bus, receiving bus, matched MIPS MW, RC6 MW and rating. A zero rating imposes no flow limit. Prices are the bus, original MIPS price and RC6 price. The selection objective has a separate dual vector.

## 常驻回放、储能和协议 · Replay, storage and protocol

在原生 Linux x86-64 Docker 主机的主仓目录，用安装包的 `adapters/volt` 构建单独的测试目录。将命令中的路径替换为解压后的实际路径。测试在固定摘要的镜像基础上安装依赖，计算时断网。原始环境和结果见[补测记录](../evidence/preview)。

On a native Linux x86-64 Docker host, use a clean main repository checkout and the released binary. Replace the example binary path. The host builds the environment before running the measurements with networking disabled. [Input list](../evidence/preview/INPUTS.sha256) · [Workflow receipt](../evidence/preview-receipt.json)

```sh
python3 -B validation/preview/stage.py out/preview /path/to/adapters/volt
bash out/preview/benchmarks/native/host.sh
```

[回放脚本](../validation/preview/native_pairs.py)每组先单独计算计划、建立连接。首次回放与 5 次交替的常驻测量分别记录。按每对 PyPSA 耗时除以 VOLT 耗时，取中位数。原生成果包含两套软件的逐时摘要、首次计时、告警编号、另行复核的母线数据最大偏差。储能四个场景各运行一对，另计后续交流检查。MCP 通过本地标准输入输出测试。

The [replay experiment](../validation/preview/native_pairs.py) separates schedule optimization, process connection and the first call from five alternating timed pairs. Speedup is the median of per-pair ratios. Independent audit calls compare every bus voltage and angle. The paired row export records hourly summaries. Storage runs have one pair each and separate post-dispatch AC checks. MCP tests exercise a local stdio client and server.
