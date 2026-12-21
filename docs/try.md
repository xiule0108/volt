# 从示例开始 · Try the examples

[安装包与校验值 / Downloads](https://github.com/xiule0108/volt/releases/tag/v0.2.0-rc6-preview) · [重做实验 / Reproduce](reproduce.md) · [可信基础 / Trust base](verification.md)

## 首次运行 · First run

在 Linux x86-64（AVX2、FMA）下载同一版本的 ZIP 和 .sha256 文件，进入下载目录运行以下命令。首个设备示例和直流调度示例只需内核与包内数据。

On x86-64 Linux with AVX2 and FMA, download the release ZIP and its .sha256 sidecar. From the download directory, run the bundled examples using just the kernel and the example data.

```sh
sha256sum -c VOLT-0.2.0-rc6-preview-linux-amd64.zip.sha256
unzip VOLT-0.2.0-rc6-preview-linux-amd64.zip
cd VOLT-0.2.0-rc6-preview-linux-amd64
sha256sum -c SHA256SUMS
./adapters/volt --version
./adapters/volt inspect adapters/examples/substation.json
./adapters/volt dcopf adapters/examples/market.json --ledger
```

第一份 JSON 的 `buses` 中，原母线 102 与 103 经闭合母联归入同一个编译编号 102。第二份 JSON 的 `status` 为 `DC_OPTIMAL_KKT`，`cost_per_hour` 约为 18,000，单位由输入报价决定。线性直流模型用于有功与经济约束，电压、无功和两端电流需用交流模型另核。

In the first report, closed bus coupling makes original buses 102 and 103 share compiled bus 102. The second reports `DC_OPTIMAL_KKT` and an hourly objective near 18,000 in the bid units. Use a separate AC check for voltage, reactive power and both terminal currents.

## 接回现有环境 · Use the adapters

在解压目录按 [INSTALL 说明](reproduce.md)配置各自环境。pandapower 与 MATPOWER 的调用示例见该页。对已安装 PyPSA 的环境，使用单独的 Python 环境，参考[复测版本](../validation/preview/pypsa.txt)。先在自己的可信模型上用 PyPSA 求出发电和储能计划，`Replay.run` 输出每个时点的最低电压、最高负载率、限值判断和过载线路名。网络变化时复核模型和重建状态。需要逐母线数据时使用 `audit=True`。下列代码以已求解的 `n` 为输入。

See [installation](reproduce.md) for pandapower and MATPOWER. Use a separate [PyPSA environment](../validation/preview/pypsa.txt). With `PYTHONPATH` and `VOLT_STUDY` set to the unpacked adapters and executable, supply a trusted PyPSA network `n` with solved generator and storage schedules. Replay produces per-snapshot voltage minima, maximum loading, limit flags and overloaded line IDs. Use audit mode for individual buses.

```python
from volt_replay import Replay
with Replay() as worker:
    hourly = worker.run(n)
    print(hourly.loc[~hourly.limit_pass].head())
    bus_results = worker.run(n, audit=True)
```

跨时段连续储能优化与计划回放分别调用。`optimize_storage` 由 Python 组装稀疏模型，HiGHS 求解，Rattle 生成系数并复核能量递推。对照配置见[储能实验](../validation/storage_cases.py)。仅在本机对可信示例使用 MCP。独立环境安装 `mcp==1.30.0` 后，将客户端的 stdio 命令设置为该环境的 Python，参数为 `-B` 和解压目录内 `adapters/volt_mcp.py` 的绝对路径。默认目录为脚本旁的 examples。依次调用 `list_grids`、`open_scenario`、`device_rows`、`run_scenario`，用 `edit_device` 修改副本，按新版本号重算，最后用 `undo_edit` 和 `close_scenario`。见[协议测试](../validation/mcp_cases.py)。

For intertemporal dispatch, [the storage test](../validation/storage_cases.py) exercises Python sparse assembly, HiGHS optimization and Rattle coefficient and energy checks. For local MCP, install `mcp==1.30.0` in an isolated environment, and use that Python executable with `-B` and the absolute path to `adapters/volt_mcp.py` as stdio arguments. Start with the included examples, edit copies and use the returned version on each call. See the [protocol example](../validation/mcp_cases.py).

[适用设备与限制](inputs.zh-CN.md) · [Model and constraints](inputs.md)
