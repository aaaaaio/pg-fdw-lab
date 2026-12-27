# PostgreSQL 跨分片销售额排名查询优化

[课程报告](report/) · [SQL](sql/) · [实验数据](evidence/)

实验用两个 PostgreSQL 实例分别存放两个地区的销售记录，每个地区 30 万笔。第三个实例作为协调节点，通过 `postgres_fdw` 访问两张销售表，统计各商品在两地的销售总额，取前 20 名。

[原查询](sql/detail.sql)先用 `UNION ALL` 合并两张表，再按商品编号求和。虽然最后只返回 20 行，协调节点仍要读完 60 万条明细。每片有 1,000 种商品时，[执行计划](evidence/1000/A.json)中两次 `Foreign Scan` 共耗时 380.892 ms，约占本次执行时间的 83%。

## 查询改写

实验分别调整了 `fetch_size` 和 `GROUP BY` 的执行位置。前者决定一次从分片读取多少行，后者决定分片传回交易明细还是每种商品的销售额小计。

[改写后的查询](sql/partial.sql)先在两个分片上分别求和，协调节点再按商品编号合并小计。`LIMIT 20` 仍放在最外层，因为同一件商品在两个地区都排在第 20 名以外，合计销售额仍可能进入前 20。销售额相同时按商品编号升序排列。

## 实验结果

三个实例均运行在同一台 Windows 主机上，使用 PostgreSQL 16.4 和本机回环连接。每片交易笔数固定，只改变商品种类数。表中为预热后 12 轮查询的时延中位数（ms），列名中的数字为 `fetch_size`。

| 每片商品数 | A 明细 / 100 | B 明细 / 5,000 | C 小计 / 100 | D 小计 / 5,000 |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 423.75 | 221.93 | 53.59 | **52.82** |
| 30,000 | 462.29 | 244.21 | 119.19 | **91.03** |
| 300,000 | 532.08 | **301.03** | 681.30 | 473.35 |

每片有 1,000 种商品时，每种商品的 300 笔交易可以合成一条小计。按每批 5,000 行读取时，两个分片各返回 1,000 行，各取一次就能读完。与同批量传输明细相比，查询耗时从 221.93 ms 降至 52.82 ms。

每片有 30 万种商品时，每种商品只有一笔交易。分片做完分组仍要返回 30 万行，协调节点还得再汇总一次。同样每批取 5,000 行，直接传明细用时 301.03 ms，先求和则要 473.35 ms。

![不同商品种类数下各项调整带来的时延降幅，负值表示耗时增加](figures/effects.png)

[策略选择实验](route.py)只比较 B 和 D。程序根据 PostgreSQL 的统计信息估算两地小计条数占交易总笔数的比例。分界值取自主实验中 10% 和 100% 的几何平均值，即 31.62%。估计比例不超过该值时用 D，否则用 B。

[另外五组数据](evidence/holdout/routes.csv)中，有一组的选择与实测结果不符。两地各有 15 万种商品时，估计比例是 49.37%，实际是 50%，按两者计算都会选 B。但这组数据中 B 的时延中位数为 268.49 ms，D 为 252.62 ms。

## 实验记录与统计

仓库保留了 1,578 条查询计时记录。以下命令在项目根目录运行，默认读取 `evidence/`，只依赖 Python 标准库，无需启动数据库。

```powershell
python summarize.py
python analysis_extra.py
```

[summarize.py](summarize.py) 汇总各组时延、回传行数、`FETCH` 次数和响应字节数，并输出五组策略验证结果。[analysis_extra.py](analysis_extra.py) 根据交易生成规则独立计算榜单，核对顺序和金额，再统计逐轮时延差、并发吞吐量和[单侧聚合](sql/hybrid.sql)的耗时。

| 实验 | 记录数 | 原始数据 |
| --- | ---: | --- |
| 四种查询配置 | 144 | [1,000 种](evidence/1000/)、[30,000 种](evidence/30000/)、[300,000 种](evidence/300000/) |
| 自动选择查询方案 | 150 | [统计信息与逐轮耗时](evidence/holdout/) |
| 批量、并发和单侧聚合 | 642 × 2 | [首次运行](evidence/extra/)、[重新建库后运行](evidence/repeat/) |

主实验的 `timings.csv` 记录客户端耗时。等待事件和通信量由 [observe.py](observe.py) 单独采集，分别写入 `samples.csv` 和 `wire.csv`。并发实验中，同一轮请求共用一个 `wall_ms`，计算吞吐量时每轮只取一次。

## 本地复现

实验环境为 Windows x64、Python 3.12，完整配置见 [environment.json](evidence/environment.json)。在项目根目录打开 PowerShell，预留约 1 GB 磁盘空间。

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

[run.py](run.py) 按 [data.sql](sql/data.sql) 生成交易记录，预热后在每轮随机安排四种配置的执行顺序。[extend.py](extend.py) 执行两次，对应两次独立建库。新结果写入 `runs/replay/`，重跑时需换用新目录。

只跑一组主实验可在安装依赖后执行：

```powershell
& $py run.py --groups 1000 --rounds 3 --out runs/demo
```

[cluster.py](cluster.py) 默认在 `127.0.0.1` 上启动临时实例，实验使用 55420 至 55424 端口。端口冲突时可给启动实验的命令加上 `--base 56420`。实例正常退出后会清理临时数据目录。

Windows 下首次运行会从 [Maven Central](https://repo.maven.apache.org/maven2/io/zonky/test/postgres/embedded-postgres-binaries-windows-amd64/16.4.0/) 下载 PostgreSQL 16.4，校验 SHA-256 后缓存在 `.runtime/`。已有 PostgreSQL 16 的环境可将 `PG_BIN` 指向安装目录下的 `bin`，安装中需包含 `postgres_fdw`、`initdb` 和 `pg_ctl`。

<details>
<summary>图表和报告</summary>

沿用上面的虚拟环境，系统需安装微软雅黑或 Noto Sans CJK SC。

```powershell
& $py -m pip install -r report/requirements.txt
& $py figures.py
& $py charts_extra.py
& $py academic_figures.py
& $py report/build.py
```

绘图脚本默认使用仓库中的实验记录。[build.py](report/build.py) 生成 Word 文档和代码清单图片，PDF 由 Word 导出。使用新数据绘制主实验图时，运行 `& $py figures.py --root runs/replay --out runs/charts`。报告正文及表格中的数值不会自动更新。

</details>

<details>
<summary>终端记录</summary>

[采集脚本](capture/live.cjs) 在 Windows 下启动一轮新的补充实验，通过 xterm.js 显示进程输出，再用 Playwright 截图。运行前需安装 Edge、Node.js 和 npm。

```powershell
& $py -m pip install pywinpty==2.0.15
npm install --no-save --package-lock=false playwright @xterm/xterm@5.5.0
$env:LAB_PY = (Resolve-Path $py).Path
node capture/live.cjs runs/captured
```

首次运行保留了截图和 CSV，采集进程退出时未写出 ANSI 流。修正退出检测后重新建库，保存了[完整终端输出](evidence/repeat/console.ansi)。两次运行的 JSON 文件按原文件名分别汇总在 [extra/observations.json](evidence/extra/observations.json) 和 [repeat/observations.json](evidence/repeat/observations.json) 中。

</details>
