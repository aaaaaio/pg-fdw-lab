# PostgreSQL 跨分片销售额排名查询优化

[课程报告与排版源码](report/) · [三种查询写法](sql/) · [原始测量记录](evidence/) · [实验环境](evidence/environment.json)

两个地区各保存 30 万笔交易，总部要按两地销售额之和列出前 20 种商品。最初的查询从两个地区逐批读取全部明细，最后只向客户端返回 20 行。一次实际执行中，仅两次远程扫描就用了 380.892 ms，占这次查询执行时间的 82.9%。

实验分别改了两处：增大 `postgres_fdw` 每次取数的批量；把按商品求和的步骤移到分片，协调节点只合并两地的小计。两项改动可以独立使用，因此一共比较四种配置。

## 在什么情况下值得先求和？

每片的交易笔数始终是 30 万。下表按每片的商品种类数分组，列出每种配置 12 轮查询的时延中位数，单位为 ms。列名中的数字是每批最多读取的行数。

| 每片商品数 | A 明细 / 100 | B 明细 / 5,000 | C 小计 / 100 | D 小计 / 5,000 |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 423.75 | 221.93 | 53.59 | **52.82** |
| 30,000 | 462.29 | 244.21 | 119.19 | **91.03** |
| 300,000 | 532.08 | **301.03** | 681.30 | 473.35 |

![不同商品种类数下，改变批量和聚合位置对时延的影响。负值表示变慢。](figures/effects.png)

**第一行看传输量。** 每种商品在当地有 300 笔交易，一条小计可以替代 300 条明细。B 和 D 每批都取 5,000 行，D 只需接收 2,000 行，而 B 要接收 60 万行。两者的时延中位数分别为 52.82 和 221.93 ms。若以 A 为基准，加速比是 8.02，但其中还包括增大批量的收益。

**最后一行看对照组。** D 比 A 快 11.0%，却比 B 慢 57.2%。每种商品只有一笔交易时，求和前后行数相同。A 换成 D 同时改变了两项条件；只有将 D 与同批量的 B 比较，才能看出分片求和在这组数据上增加了开销。

三个 PostgreSQL 16.4 实例运行在同一台 Windows 主机上，通过本机回环通信。结果适用于这里的模拟数据和实测环境，不能据此推算跨机房部署的查询时延。

## 从原始记录核对结果

在仓库根目录运行以下两条命令即可，无需安装数据库或第三方 Python 包。归档分析使用 Python 3.12。

```powershell
python summarize.py
python analysis_extra.py
```

以报告表 4 的第一行为例，`summarize.py` 输出的前几列应为：

```text
groups case median_ms q1       q3       rows   fetches rx
1000   A    423.7482  420.3188 432.1810 600000 6002    14115910
```

`rows` 是两个分片返回的总行数；`fetches` 是抓取命令数；`rx` 是分片发给协调节点的响应字节数，不含 TCP/IP 首部。这里多出的两次请求有具体原因：每片 30 万行恰好取满 3,000 批，每个分片都要再取一次空结果才能确认结束。

| 报告中的问题 | 记录与实现 |
| --- | --- |
| 两个远程扫描耗时多少？ | [基线计划](evidence/1000/A.json) 中的两个 `Foreign Scan`；[优化计划](evidence/1000/D.json) 中的 `Remote SQL` 可检查分组位置。 |
| 计时与通信量怎样得到？ | [逐轮耗时](evidence/1000/timings.csv)、[等待采样](evidence/1000/samples.csv)、[链路计量](evidence/1000/wire.csv) 分开采集。计时直接连接分片，不经过[观测程序](observe.py)。 |
| 商品种类增加后结果如何变化？ | [每片 1,000 种](evidence/1000/)、[每片 30,000 种](evidence/30000/)、[每片 300,000 种](evidence/300000/) 分别保留了 A 至 D 的执行计划和榜单。 |
| 并发查询与单侧聚合是否稳定？ | [首次实验](evidence/extra/)和[重新建库后的复跑](evidence/repeat/)各含 642 次计时。并发吞吐量按每轮完成请求数除以该轮用时计算，不累加同一轮重复出现的 `wall_ms`。 |
| 自动选择方案在哪一组出错？ | [五组验证数据](evidence/holdout/routes.csv)中的 `chosen` 是选择结果，`lookup_ms` 是读取统计信息的时间，`ms` 是本次总耗时。 |

### 两处容易影响结论的细节

**排名必须在全局汇总之后截取。** [明细查询](sql/detail.sql)和[两阶段查询](sql/partial.sql)均按销售额降序、商品编号升序排列。在每片有 30 万种商品的一组中，第 20、21 名同为 195,430 分。编号 108778 应排在 208769 之前。[独立计算程序](analysis_extra.py)逐项核对商品编号、金额和顺序。先取各地前 20 名再合并可能漏掉在两地都排第 21、但合计后进入前 20 的商品。

**选对 SQL 不等于没有额外开销。** [选择程序](route.py)用两片的估计商品数之和除以估计交易总笔数。比例不超过 31.62% 时选 D，否则选 B。这个分界值是主实验中 10% 与 100% 的几何平均值，在验证前确定。五组数据中有四组选中了中位数较低的固定方案。

每片 15 万种商品是例外。估计比例为 49.37%，实际为 50%，都高于分界值。固定使用 B 和 D 的时延中位数相差 15.87 ms，而自动选择 B 的策略 R 比 D 慢 21.98 ms。R 还要读取统计信息，三种方案也分别计时，不能把这两个差值相减当作查询统计信息的耗时。

## 重新建库并运行实验

在 Windows x64、Python 3.12 环境下，进入仓库根目录，打开 PowerShell。第一次运行需要联网下载依赖，建议预留至少 1 GB 磁盘空间。

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt

& $py run.py --out runs/replay
& $py route.py --out runs/replay/holdout
& $py extend.py --out runs/replay/extra
& $py extend.py --out runs/replay/repeat

& $py summarize.py runs/replay
& $py analysis_extra.py runs/replay
```

[主实验](run.py)生成三组交易数据，预热后逐轮随机安排四种配置的执行顺序，共 144 次计时。[策略验证](route.py)另测 150 次。[补充实验](extend.py)独立运行两次，每次包括 96 次批量对照、450 次并发请求和 96 次[单侧聚合对照](sql/hybrid.sql)。归档共 **1,578 条计时记录**，不含预热和单独的执行计划采集。

新结果写入 `runs/replay/`，不覆盖 `evidence/`。再次运行请换用新的目录名。只演示主实验的一组配置时，可在安装依赖后执行 `& $py run.py --groups 1000 --rounds 3 --out runs/demo`。完整分析需要上面的全部实验。

- **数据库**：Windows 首次运行从 [Maven Central](https://repo.maven.apache.org/maven2/io/zonky/test/postgres/embedded-postgres-binaries-windows-amd64/16.4.0/) 下载 PostgreSQL 16.4 二进制包并校验 SHA-256，缓存于 `.runtime/`。也可设置 `PG_BIN` 指向已有的 PostgreSQL 16 的 `bin` 目录，安装中须含 `postgres_fdw`、`initdb` 和 `pg_ctl`。
- **端口与数据**：默认使用 `127.0.0.1` 的 55420 至 55424 端口。端口冲突时给启动实验的脚本加上 `--base 56420`。实例使用独立临时目录和随机口令，正常退出后停止并清理。为计量明文命令，仅在本机回环上运行，不要连接生产数据。
- **结果差异**：处理器、缓存、系统调度和统计信息抽样都会影响实测结果。复现时应先核对榜单及分组位置，再比较同一环境下不同方案的耗时。

<details>
<summary>归档文件与重跑结果的区别</summary>

交易由 [data.sql](sql/data.sql) 按固定公式生成。新一轮的排名应与同组归档结果一致，耗时与采样次数则可能不同。每轮补充实验的 JSON 记录在仓库中按原文件名合并到 [首次记录](evidence/extra/observations.json) 和 [复跑记录](evidence/repeat/observations.json)，自行运行时分别写出。终端截图由单独的采集步骤生成。

</details>

<details>
<summary>重绘图表与生成 Word 报告</summary>

沿用上面的虚拟环境，准备微软雅黑或 Noto Sans CJK SC 字体。以下命令读取仓库内的归档数据：

```powershell
& $py -m pip install -r report/requirements.txt
& $py figures.py
& $py charts_extra.py
& $py academic_figures.py
& $py report/build.py
```

[排版脚本](report/build.py)生成带行号的代码清单图片与 Word 文档，PDF 由 Word 导出。若要为新数据绘制主实验图，可运行 `& $py figures.py --root runs/replay --out runs/charts`。重跑实验不会改写报告中的分析文字或表格。

</details>

<details>
<summary>重新采集终端截图（可选）</summary>

此步骤还需要 Windows、Edge、Node.js 和 npm。它将启动一轮新的补充实验，输出目录须尚未使用。

```powershell
& $py -m pip install pywinpty==2.0.15
npm install --no-save --package-lock=false playwright @xterm/xterm@5.5.0
$env:LAB_PY = (Resolve-Path $py).Path
node capture/live.cjs runs/captured
```

[采集脚本](capture/live.cjs)将本机伪控制台输出送至 xterm.js，再由 Playwright 截取各阶段画面。首次采集保留了 PNG 和 CSV，但包装进程退出时未写出 ANSI 流。修正退出检测后，从空集群独立复跑并保留了[完整终端记录](evidence/repeat/console.ansi)。

</details>
