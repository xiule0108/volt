# Sources and credits · 来源与致谢

[Apache-2.0](LICENSE) covers original VOLT software and documentation. The following works retain their own terms. The evidence is generated from public benchmarks and synthetic examples. Input case files are fetched separately.

VOLT 原创代码与文档采用 Apache-2.0。上游项目、算例及相关数据适用各自条款。仓库记录公开基准及合成示例的实验输出，原始算例由复现脚本按摘要另行取得。

## Networks · 算例

- [MATPOWER 8.1](https://github.com/MATPOWER/matpower/tree/8.1) and [its license notice](tests/cases/MATPOWER-LICENSE). See [input object identifiers](tests/cases/git-blobs.json) and [additional cases](docker/fetch-data.sh). The MATPOWER software license and individual data terms are separate. Cite R. D. Zimmerman, C. E. Murillo-Sánchez and R. J. Thomas, [MATPOWER](https://doi.org/10.1109/TPWRS.2010.2051168), IEEE Transactions on Power Systems, 2011.
- [case1354pegase](https://github.com/MATPOWER/matpower/blob/8.1/data/case1354pegase.m), [case2869pegase](https://github.com/MATPOWER/matpower/blob/1a828c7af590714499284e36ee9c81273388c594/data/case2869pegase.m) and [case9241pegase](https://github.com/MATPOWER/matpower/blob/1a828c7af590714499284e36ee9c81273388c594/data/case9241pegase.m) © 2015, 2016 Cédric Josz, Stéphane Fliscounakis, Jean Maeght and Patrick Panciatici. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). These are fictitious benchmark networks. VOLT converts tables, perturbs loads or limits in specified tests and reports derived values including voltages, branch measurements, dispatches and selected inputs for comparison.
- For PEGASE results please cite C. Josz, S. Fliscounakis, J. Maeght and P. Panciatici, [AC Power Flow Data in MATPOWER and QCQP Format](https://arxiv.org/abs/1603.01533), 2016, and S. Fliscounakis, P. Panciatici, F. Capitanescu and L. Wehenkel, [Contingency ranking with respect to overloads in very large power systems](https://doi.org/10.1109/TPWRS.2013.2251015), IEEE Transactions on Power Systems, 2013.
- Distribution examples use [pandapower 3.5.6](https://github.com/e2nIEE/pandapower/tree/v3.5.6/pandapower/networks) including the CIGRE MV benchmark and MV Oberrhein. Generated scenarios are documented in [feeders.py](validation/feeders.py). The PyPSA networks use [synthetic generators and load profiles](validation/models.py).

PEGASE 为虚构的标准测试电网。表格转换、场景扰动、计算结果和用于复核的部分输入字段由实验生成或整理。以上列出原作者、算例来源、许可和论文。机组行可以表示等值聚合资源。

## Runtime and build · 运行与构建

The executable uses the [Rattle](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) library. See the [license](notices/Rattle-LICENSE), [notice](notices/Rattle-NOTICE), [library credits](notices/Rattle-library-NOTICE) and the additional license texts in the binary archive. The exact compiler comes from an [unofficial prebuilt distribution](https://github.com/Abreto/rattle-prebuilt/releases/tag/build-3237c1496), with its [build record](notices/compiler-build.txt) and checksums in [prepare.sh](docker/prepare.sh).

Rattle 运行库的许可与署名随安装包提供。构建使用上述第三方预编译工具链，版本和摘要见构建记录。宿主依赖单独安装，包括 [pandapower](https://www.pandapower.org/)、[PyPSA](https://pypsa.org/)、[HiGHS](https://highs.dev/)、[MATPOWER](https://matpower.org/)、[GNU Octave](https://octave.org/) 和 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)。
