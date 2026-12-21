# VOLT 0.2.0-rc6-preview · Research Preview

[中文](README.zh-CN.md) · [Install and reproduce](docs/reproduce.md) · [Inputs and units](docs/inputs.md) · [Rattle field notes](https://github.com/xiule0108/rattle-field-notes/blob/v0.2.0-rc6-preview/README.md)

## Start here

VOLT checks an existing schedule or equipment ledger, identifies limit violations by original ID and cross-checks dispatch. Use trusted inputs for offline research and teaching. The single executable targets x86-64 Linux with AVX2 and FMA. Dispatch instructions and settlement remain with the responsible systems.

[Get the RC6 package and checksum](https://github.com/xiule0108/volt/releases/tag/v0.2.0-rc6-preview) · [Run two examples](docs/try.md) · [Verification scope and trust base](docs/verification.md) · [Data credits](ATTRIBUTION.md)

| Starting point | Entry point | Return |
|---|---|---|
| pandapower equipment ledger | `pandapower_study(net)` | Bus and device IDs, both terminal currents and incomplete limits |
| MATPOWER case | `volt_study` or `volt_check_dispatch` | AC flow, uniform-bid DC allocation or an issued schedule check |
| PyPSA generation and storage plan | `Replay.run(n)` | Minimum voltage, maximum loading, limit decision and overloaded lines per hour |

## Replaying an existing schedule

A native x86-64 Linux runner with an AMD EPYC 9V45 used one logical CPU and identical synthetic plans. PyPSA 1.2.4 builds hourly flow tables via `n.pf` and extracts the alerts. A persistent VOLT process returns the same four summary fields directly in batches. Intermediate output volumes differ. Schedule optimization, connection, initial calls, full bus audits and export are separate. Each row uses five alternating warmed pairs. The speed column is the median of the five ratios.

| Synthetic buses | Hours | PyPSA median | VOLT median | Paired speedup |
|---:|---:|---:|---:|---:|
| 100 | 168 | 1,032.78 ms | 7.99 ms | 131.63× |
| 100 | 24 | 263.62 ms | 3.77 ms | 69.85× |
| 2 | 24 | 229.30 ms | 2.04 ms | 112.16× |
| 2 | 168 | 944.93 ms | 2.37 ms | 399.81× |
| 2 | 8,760 | 42,528.09 ms | 16.68 ms | 2,549.55× |

The 100-bus network is a star with 99 lines. The first 168-hour replay took 14.82 ms plus 0.68 ms to connect. The full-year row uses **two buses and one line**. All 9,144 synthetic time steps agreed on the limit decision and the set of overloaded lines. The two-bus year had 6,338 overloaded hours. [Host](evidence/preview/host.txt) · [Paired samples](evidence/preview/pairs.jsonl) · [Hourly rows](evidence/preview) · [Recompute](validation/preview/verify.py)

**Storage optimization has a separate clock.** Python assembles a sparse model, HiGHS 1.16.1 solves it and Rattle supplies coefficients and checks energy. Four synthetic 168-hour cases with 100 and 1,000 buses and static or time-varying bids each had one timed pair. Ratios ranged from 4.56× to 7.68×. Cost and feasibility checks passed. With static bids the largest state-of-charge gaps were 16 and 20 MWh respectively. Each time-varying example stayed below 10⁻⁶ MWh. [Storage record](evidence/preview/storage.jsonl)

**Contingencies, fault current and device-level checks.** The 1,354-bus PEGASE run classified 1,991 branch outages into 1,428 converged cases, 561 islanding events and two failed solves. Check operating limits separately after convergence. On a synthetic 4,096-node grid the maximum three-phase fault current difference against two pandapower paths was 1.20×10⁻¹¹ kA. A scripted local MCP client made 29 requests to a service exposing eight tools, covering edits, undo, rejected inputs and 8,760 steps. [Outages](evidence/batch.jsonl) · [Faults](evidence/fault.jsonl) · [MCP protocol](evidence/preview/mcp.json)

## One call from an engineering ledger

The host dependency stack and Numba were warm. Each timed call started with a supplied, independent network, included conversion, solution, checks and result tables, and charged VOLT for its subprocesses and pipes. Each runner measured all six call orders three times per network. The range below spans three runner medians of within-pair pandapower 3.5.6 time divided by VOLT time.

![Median single-call speedup across three runners](docs/feeders.svg)

| Network | Buses | RC5 | RC6 | Faster RC6 calls |
|---|---:|---:|---:|---:|
| simple_four_bus_system | 4 | 0.81–0.84× | 3.14–3.34× | 54/54 |
| create_cigre_network_mv | 15 | 0.83–0.88× | 3.14–3.33× | 54/54 |
| mv_oberrhein | 179 | 0.60–0.64× | 1.64–1.87× | 52/54 |

RC6 was faster on 160 of 162 original calls and 161 of 162 calls with edited loads and line length. See the [EPYC 9V74](evidence/native1/feeders.jsonl), [Xeon 8573C](evidence/native2/feeders.jsonl) and [Xeon 6975P-C](evidence/native3/feeders.jsonl) records. Repeating the RC5 protocol with five alternating pairs on one network object gave respective ranges of **3.52–3.93×, 3.54–3.89× and 1.86–1.95×**.

The principal saving was preparation. On the 179-bus EPYC run, RC5 setup took 20.81 ms at the median, including 5.12 ms for general conversion. The subprocess and transport portion moved from 4.40 to 4.35 ms. RC6 reads eligible columns directly, retains floating terminals, initializes shifts in each supplied island and reconstructs both terminal currents. Full-call medians were 28.66 ms for RC5, 10.49 ms for RC6 and 17.16 ms for pandapower. Missing voltage limits retain the `LIMITS_INCOMPLETE` status.

A [separate diagnostic](evidence/native4/latency.jsonl) recorded [Python collection events](https://docs.python.org/3.12/library/gc.html#gc.callbacks) with default collection settings. RC6 was faster in 179/180 fresh-copy pairs and 178/180 pairs on an existing network with changing loads. The two slowest RC6 samples included 139.49 and 137.24 ms of generation-2 collection. Event timings apply to this diagnostic run.

| 179-bus RC6 calls | Median | P95 | P99 | Maximum |
|---|---:|---:|---:|---:|
| Fresh copies | 9.52 ms | 10.84 ms | 15.13 ms | 151.01 ms |
| Reused object with changing loads | 9.16 ms | 10.17 ms | 18.81 ms | 147.18 ms |

Original calls retain the earlier stopping thresholds of 10⁻⁹ MVA for pandapower and 10⁻¹⁰ pu for VOLT. At 0.92 load and 1.0008 times the first line length on the 1 MVA four-bus case, the maximum angle difference was 1.153×10⁻⁷ degrees, exceeding the 10⁻⁷ threshold. Tightening pandapower to 10⁻¹⁰ MVA increased its iteration count from three to four and reduced the difference to 2.84×10⁻¹⁴ degrees. Edited trials use these aligned numerical tolerances. See [nine threshold combinations](evidence/native3/tolerance.jsonl) and [72 perturbations plus 23 boundary controls](evidence/native3/controls.jsonl).

## Why a generator can differ by over 1,000 MW

In the [standard DC model](https://matpower.app/manual/matpower/StandardDCOPF.html) each of the 1,991 branches has equal and opposite real power at its terminals. Fixed demand and shunts therefore fix total generation. All 260 online units have a marginal bid of one and zero quadratic and constant coefficients. Multiple feasible dispatches cost 73,059.67. Changing only the four MIPS convergence tolerances from 10⁻¹⁰ to 10⁻⁹ moved an individual unit by up to 1,071.52 MW while cost changed by 4.07×10⁻¹⁰.

![Dispatch at generator row 126 on bus 4231](docs/dispatch.svg)

- **Original linear objective.** The maximum difference against the original MIPS dispatch grew from 1,245.50 MW for RC5 to 1,285.00 MW for RC6, an increase of 39.50 MW. At row 126, bus 4231, MIPS selected 1,352.92 MW and RC6 selected 2,637.92 MW. Direct unit replication exceeds the 0.01 MW threshold.
- **Shared selection rule.** Among equal-cost schedules minimize Σ(Pᵢ−PGᵢ)². RC6 uses an active set with a full quadratic fallback, then checks original costs, prices and constraints. MATPOWER solves the same selection problem independently from the original data. The maximum differences are **1.33×10⁻⁸ MW** for units and 7.40×10⁻⁹ MW for branches. Squared movement from the input fell 66.54%, from 98,258.38 to 32,879.17 MW². This rule applies when all online linear bids are identical in a lossless DC problem.
- **Issued schedule.** [volt_check_dispatch](adapters/volt_check_dispatch.m) checks the supplied MW and returns a separate proposal. The original MIPS plan moved by at most 2.50×10⁻¹² MW. Adding 1 MW produced a balance diagnostic. A balanced swap exceeding one maximum by 10 MW identified generator row 85, bus 2934. These checks start from a supplied dispatch and carry no fresh-solve speed credit.

| Shared rule, 12 pairs per runner | MATPOWER median | RC6 median | Median paired speedup |
|---|---:|---:|---:|
| [Xeon 8573C](evidence/native2/ties.jsonl) | 270.42 ms | 59.10 ms | 4.59× |
| [Xeon 6975P-C](evidence/native3/ties.jsonl) | 197.61 ms | 43.37 ms | 4.66× |

MATPOWER 8.1 ran on GNU Octave 7.3.0 with MIPS. Each timed selection used one solve. The original economic price reference was computed separately. Previous RC5 medians were 58.50 and 43.00 ms. On the 2,869- and 9,241-bus extensions, maximum unit errors were 0.001873 and 0.000744 MW, both below 0.01 MW. A separate [1,354-bus AC comparison](evidence/native3/market.jsonl) still exceeds that threshold at 0.050739 MW.

The [first run](evidence/runs/native1-excerpt.txt) completed the feeder and original-offer comparisons and failed the secondary MATPOWER solve. The [eight-scale control](evidence/native2/scale.jsonl) reproduced that failure at factor 100 with a gradient condition of 1.97×10⁻⁹. Using half the squared per-unit displacement, factor 1, reduced it to 8.00×10⁻¹⁴ while keeping all four tolerances at 10⁻¹⁰. Factor 0.001 converged with a 0.01732 MW discrepancy. The delivered implementation fixes the factor at 1 and was rerun on the third host.

## Proof scope

The [contract](specs/Lib.antt) and [ordered accessor](src/verified.rt) bind each valid row to its ordered endpoints in both directions. Wrong column, wrong row, swapped endpoints and a missing return each failed the proof. Overwriting the result in the caller triggered `DEVICE_ENDPOINTS` against the pair saved during construction. Serializing the wrong current still passed build and execution, and an external check detected a 0.271085 kA change. [Twelve controls](evidence/mutations.jsonl) yielded seven proof rejections, four runtime rejections and one external detection. The earlier lookup issue was a missing VOLT contract.

The [proved binary](evidence/actions.json) is 745,968 bytes. The kernel comprises 5,493 Rattle lines. All [14 local groups](evidence/checks.tsv) passed. Across [13,992 buses in nine networks](evidence/per_bus) the maximum voltage magnitude and angle differences were 2.42×10⁻¹³ pu and 2.22×10⁻¹¹ degrees. [512 two-bus tests](evidence/stress_linear.jsonl) used analytical optima. [128 independent constrained problems and their reversed orderings](evidence/dispatch.jsonl) yielded 256 comparisons with a maximum error of 7.30×10⁻⁶ MW. Four near-tie controls used the general solver.

[Summary](evidence/summary.json) · [Run receipts](evidence/runs/receipts.json) · [Apache-2.0 license](LICENSE)
