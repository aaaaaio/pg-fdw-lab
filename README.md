# PostgreSQL 跨分片聚合查询的通信开销与执行策略优化

[课程报告（PDF）](report/report-v7.pdf) · [可编辑文档](report/report-v7.docx) · [查询实现](sql/) · [实验记录](evidence/) · [代码清单图片](report/listings/)

两个区域各保存 30 万笔交易。要按总销售额排出前 20 种商品，协调节点需要从两个分片各取多少行？

按交易明细汇总时，协调节点需要读取 60 万行。如果每个分片只有 1,000 种商品，先在分片内按商品求和，协调节点就只需合并 2,000 行小计。本实验中，**在每批同为 5,000 行的条件下，查询时延中位数由 221.93 ms 降至 52.82 ms**。但当每笔交易都对应不同商品时，分片内的求和无法减少传输行数，反而增加了执行时间。

## 实验结果

一个协调实例通过 `postgres_fdw` 访问两个独立的 PostgreSQL 16.4 实例。每片固定 30 万行，分别改变商品种类数、聚合位置及每次 `FETCH` 的行数。下表为各配置 12 轮查询的时延中位数，单位为毫秒。

| 每片商品数 | A 明细，100 行/批 | B 明细，5,000 行/批 | C 小计，100 行/批 | D 小计，5,000 行/批 |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 423.75 | 221.93 | 53.59 | **52.82** |
| 30,000 | 462.29 | 244.21 | 119.19 | **91.03** |
| 300,000 | 532.08 | **301.03** | 681.30 | 473.35 |

![三种商品基数下四种查询配置的时延对比](figures/scale.png)

- **批量抓取的作用（A 与 B）**：每片有 1,000 种商品时，两种方案都返回 60 万行。增大批次减少了抓取次数，时延降低约 47.6%。
- **局部聚合的代价（B 与 D）**：在每片有 30 万种商品的情况下，D 比 B 慢 57.2%。此时分片仍需返回全部 30 万行。
- **两项优化的合计收益（A 与 D）**：每片有 1,000 种商品时，加速比为 8.02，分片响应载荷从 14,115,910 字节降至 52,156 字节。该加速比包含批次变化，不能全部归因于局部聚合。

三个实例均部署在同一台 Windows 主机上。字节数按回环连接上分片发往协调端的有效载荷统计，不含协议栈包头。实验没有模拟跨机房网络，表中的绝对时延仅代表[本次环境](evidence/environment.json)。

## 查询实现与正确性

[明细查询](sql/detail.sql)先合并两片交易，再对商品求和。[两阶段查询](sql/partial.sql)先在每个分片求小计，再由协调节点对同一商品的两份小计求和。两者都在全局汇总后按销售额降序、商品编号升序取前 20 名。

为什么不在每片先取前 20 名？某件商品可能在两片都排第 21，但排在它前面的商品分属不同区域。把两个区域的销售额相加后，它仍有可能进入全局前 20。程序逐轮核对完整的有序榜单，并通过执行计划中的 `Remote SQL` 检查分组实际发生的位置。

[策略选择程序](route.py)用两个分片的估计商品数之和除以估计记录数之和，以 31.62% 为分界，在 B 和 D 之间选择。阈值取自主实验中 10% 和 100% 两个比例的几何平均值。在[五组独立数据](evidence/holdout/)中，有四组选择了时延中位数较低的方案。每片 15 万种商品的一组选择错误，报告第 7 章讨论了这一例外。

## 核对归档数据

在项目根目录运行以下命令。两个脚本只使用 Python 标准库，无需联网、安装 PostgreSQL 或启动服务。建议使用 Python 3.12。

```powershell
python summarize.py
python analysis_extra.py
```

[主实验汇总](summarize.py)输出分位数、远程行数、抓取次数、响应字节数及等待采样等指标。[补充分析](analysis_extra.py)复核有序榜单、逐轮配对区间、并发吞吐量和混合查询时延。归档共包含 **1,578 条正式计时记录**：主实验 144 条，策略选择实验 150 条，两次补充实验各 642 条。

| 需要核对的内容 | 实现 | 实验记录 |
| --- | --- | --- |
| 集群、分片和交易生成规则 | [cluster.py](cluster.py)、[data.sql](sql/data.sql) | [运行环境](evidence/environment.json) |
| 三组主实验的逐轮耗时与执行计划 | [run.py](run.py) | [1,000](evidence/1000/)、[30,000](evidence/30000/)、[300,000](evidence/300000/) |
| 会话等待、抓取次数与传输量 | [observe.py](observe.py) | [采样记录](evidence/1000/samples.csv)、[链路记录](evidence/1000/wire.csv) |
| 统计量估计与策略选择 | [route.py](route.py) | [留出实验](evidence/holdout/) |
| 批量大小、并发请求与单侧局部聚合 | [extend.py](extend.py)、[hybrid.sql](sql/hybrid.sql) | [首次运行](evidence/extra/)、[独立复跑](evidence/repeat/) |

补充实验的数据库状态与执行计划按运行批次汇总为 [首次记录](evidence/extra/observations.json) 和 [复跑记录](evidence/repeat/observations.json)。各文件的顶层键为原始 JSON 文件名，例如 `mixed-1000-H.json`。自行运行 `extend.py` 时仍会分别输出各份记录。

正式计时与动态追踪分开进行。执行计划节点耗时和等待事件样本用于定位开销，不能直接加到客户端时延上。并发吞吐量按每轮完成请求数除以该轮实际经过的时间计算，再取五轮中位数；同一轮内各行的 `wall_ms` 不能累加。

## 从头运行实验

已验证环境为 Windows x64、Python 3.12。请预留至少 1 GB 磁盘空间，尽量避免其他高负载任务。在项目根目录打开 PowerShell，依次执行：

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

新结果写入 `runs/replay/`，不覆盖 `evidence/`。再次运行请换用新的目录名。只演示主实验的一组配置时，可在安装依赖后执行 `& $py run.py --groups 1000 --rounds 3 --out runs/demo`。完整分析需要上面的全部实验。

- **数据库**：Windows 首次运行从 [Maven Central](https://repo.maven.apache.org/maven2/io/zonky/test/postgres/embedded-postgres-binaries-windows-amd64/16.4.0/) 下载 PostgreSQL 16.4 二进制包并校验 SHA-256，缓存于 `.runtime/`。也可设置 `PG_BIN` 指向已有的 PostgreSQL 16 的 `bin` 目录，安装中须含 `postgres_fdw`、`initdb` 和 `pg_ctl`。
- **端口与数据**：默认使用 `127.0.0.1` 的 55420 至 55424 端口。端口冲突时给启动实验的脚本加上 `--base 56420`。实例使用独立临时目录和随机口令，正常退出后停止并清理。为计量明文命令，仅在本机回环上运行，不要连接生产数据。
- **结果差异**：处理器、缓存、系统调度和统计信息抽样都会影响实测结果。复现时应先核对榜单及分组位置，再比较同一环境下不同方案的耗时。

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
