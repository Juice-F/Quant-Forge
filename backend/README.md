# 后端

> Tushare 和 BaoStock 的日线及复权因子下载均已接入摘要、入库及断点记录，按股票逐只执行。证券基础资料需先单独同步。

## 启动策略展示服务

在仓库根目录执行：

```powershell
.\scripts\dev.ps1
```

也可以在当前目录直接执行：

```powershell
uv run python main.py
```

## MACD 策略日线下载

在 `backend/` 目录执行，显式选择数据源（默认 `tushare`）：

```powershell
# Tushare：需要在 backend/.env 或环境变量中配置 TUSHARE_TOKEN
uv run python strategies/macd/strategy.py --source tushare --start-date 2026-01-01 --end-date 2026-11-01

# BaoStock：匿名登录，无需 Token
uv run python strategies/macd/strategy.py --source baostock --start-date 2026-01-01 --end-date 2026-11-01

# 忽略对应缓存并重新下载
uv run python strategies/macd/strategy.py --source tushare --refresh
```

Python 调用：`MACDStrategy("600519.SH", "2026-01-01", "2026-11-01", source="baostock").load_df_data()`；强制刷新用 `load_df_data(refresh=True)`。`--code` 可指定股票代码，沪深两市均使用 `600519.SH`、`000001.SZ` 的格式；BaoStock 请求时自动转换为 `sh.600519`、`sz.000001`，不支持北交所。

CSV 始终保存到 `strategy.py` 所在目录，文件名为 `<股票代码>_<数据源>_<开始日期YYYYMMDD>_<结束日期YYYYMMDD>_daily.csv`，例如 `600519.SH_baostock_20260101_20261101_daily.csv`。数据源、日期范围不同会生成不同文件；同一范围已有缓存时直接读取，获取范围内后续更新的数据需传 `--refresh`。旧的 `<股票代码>_daily.csv` 保留但不再读取，避免只有 2025 年的旧缓存导致请求 2026 年时仍返回旧数据。

日期参数接受 `YYYY-MM-DD` 或 `YYYYMMDD`，请求 Tushare 时统一为 `YYYYMMDD`，请求 BaoStock 时统一为 `YYYY-MM-DD`。两者均下载未复权日线，CSV 保留接口返回的原始字段、数值和顺序，不转换字段或单位。BaoStock 返回 `date`、`code`、`volume` 等原始字段，Tushare 返回 `trade_date`、`ts_code`、`vol` 等字段；使用 MACD 时按各数据源的字段处理。之前生成的 BaoStock 缓存经过转换，需加 `--refresh` 重新下载原始数据。

运行结束会输出实际数据起止日期、条数和文件位置。接口错误直接报错，空结果不保存为 CSV，刷新失败保留原缓存。Token 自动从 `backend/.env` 读取，已有环境变量优先。若强制刷新后仍缺 2026 年数据，需依据接口返回检查 Tushare 账号权限和服务端数据范围。

相关测试与格式检查：

```powershell
uv run --group dev pytest strategies/macd/test_download.py
uv run --group dev isort --check-only strategies/macd/strategy.py strategies/macd/test_download.py
uv run --group dev black --check strategies/macd/strategy.py strategies/macd/test_download.py
```

## 证券基础资料入库

`scripts/tushare/stock_data.py` 的 `_save_stock_basic()` 分页获取上市（L）、退市（D）和暂停上市（P）股票，合并后写入 PostgreSQL，返回 DataFrame，不再生成 CSV。

Tushare 的 `_save_stock_daily(refresh=False)` 从 `public.tushare_stock_basic` 读取全部股票，不按上市状态或上市、退市日期过滤，也不重新同步基础资料。按读取顺序去重后逐股调用 `daily` 接口，每页最多请求 5000 条并按 `offset` 继续翻页，每次请求前等待 1 秒。沿用基础资料采集的 Token 和服务地址配置。日期由摘要确定，首次下载从 `2015-01-01` 到昨天（T-1，自然日），请求接口时转换为 `YYYYMMDD`；`--refresh` 使用实例指定日期。正常空结果也记录成功进度；单只股票失败或手动中断时停止并抛出异常，下次从断点继续。与 BaoStock 一样，方法正常完成时无返回值，跳过下载时返回摘要判断结果。

日线写入 `public.tushare_stock_daily`，以 `ts_code + trade_date` 为联合主键，每只股票的待下载区间独立事务；已有记录有变化才更新，相同内容跳过。模型 `TushareStockDaily` 位于 `postgre/models.py`，保存逻辑与 BaoStock 日线统一位于 `postgre/stock_daily.py`。原始字段以 TEXT 保存，成交量 `vol` 单位为手，成交额 `amount` 单位为千元；`pre_close` 保留 Tushare 的除权昨收价口径。首次使用时在 `backend/` 目录先同步基础资料，再下载日线：

```powershell
uv run python -c "from scripts.tushare.stock_data import StockData; StockData()._save_stock_basic()"
uv run python -m scripts.tushare.stock_data --start-date 2015-01-01 --refresh
```

`scripts/baostock/stock_data.py` 的 `_save_stock_basic()` 获取接口返回的全部证券基础资料，不按 `type` 过滤，写入 PostgreSQL，无返回值。

同一类的 `_save_stock_daily(refresh=False)` 从 PostgreSQL 的 `public.baostock_stock_basic` 表读取证券基础资料，仅筛选 `type="1"` 的股票，不按 `ipoDate` 或 `outDate` 过滤，按读取顺序去重后逐股下载未复权日 K 线并写入 PostgreSQL。整个任务共用一次登录会话，每次查询前 `sleep(1)`，调用 `query_history_k_data_plus(..., frequency="d", adjustflag="3")`。基础资料仍保留全部证券，日线仅查询股票。日线下载不会再次请求或写入基础资料；基础资料表不存在或为空时，提示先同步基础资料，新增证券也需要单独同步。正常空结果跳过入库但推进断点；失败或手动中断时停止并抛出异常，下次从摘要断点恢复。方法完成时不返回逐股汇总，也不再生成行情或汇总 CSV。以 `backend/` 为运行目录，首次使用时先同步基础资料，再下载日线：

```powershell
uv run python -c "from scripts.baostock.stock_data import StockData; StockData()._save_stock_basic()"
uv run python -m scripts.baostock.stock_data --start-date 2026-01-01 --end-date 2026-11-01 --refresh
```

两种数据源均默认执行日线下载（`--data-type daily`）。普通下载的日期范围由摘要确定；传入 `--refresh` 后，使用 `--start-date` 和 `--end-date` 指定的日期，默认 `2015-01-01` 到昨天（T-1，自然日）。直接创建 `StockData()` 时使用相同默认日期范围。

日 K 线模型为 `postgre/models.py` 中的 `BaostockStockDaily`，存储逻辑位于 `postgre/stock_daily.py`。开始下载前创建 `public.baostock_stock_daily` 表，以 `code` 和 `date` 为联合主键，重复下载时更新对应记录。字段使用 TEXT 保存 BaoStock 原始字符串，仅接受未复权数据（`adjustflag=3`）。每只证券独立事务，写入失败时回滚该证券并停止任务。复用下述 `DATABASE_URL` 配置；已有 CSV 保留，需重新调用下载方法才会写入数据库。若只需基础资料，可调用 `StockData()._save_stock_basic()`。

`stock_basic.py`、`stock_daily.py` 和 `stock_adj_factor.py` 均在模块级使用 `_MODELS` 映射，通过 `source="baostock"` 或 `source="tushare"` 选择模型。日线统一调用 `create_stock_daily_table(source)` 和 `save_stock_daily(data, source, *, code=None)`，复权因子使用对应的 `create_stock_adj_factor_table(source)` 和 `save_stock_adj_factor(data, source, *, code=None)`，不再按数据源拆分函数名。

日线和复权因子分别在自己的保存函数内完成参数转换和事务写入，当前采集流程逐股串行执行。

日线保存由 SQLAlchemy 生成带参数占位符的插入/更新 SQL，通过 `exec_driver_sql()` 批量执行，数据与 SQL 分开传递，以绕过 `compiler.construct_params` 中曾出现 `unknown opcode` 的参数构造路径。此调整保留原有事务、主键和冲突更新规则；已经启动的进程需在下次启动时才会加载修改。

日线入库参数由 `itertuples()` 配合普通 Python 循环生成，缺失值转为 SQL NULL，其余值转为字符串，保持代码前导零和数据源原始单位。此处不再使用 `DataFrame.to_dict()` 或 Pandas 字符串类型转换，规避已在 Python 3.12 和 3.13 崩溃日志中反复出现的 `to_dict` 执行路径。此为针对现有崩溃路径的规避措施，需通过实际长时间采集确认稳定性。

BaoStock 的 `_read_result()` 在创建 DataFrame 时为字段名索引及数据列显式设置 `dtype=object`，保留原始 Python 字符串和空字符串。当前 Pandas 默认会将字符串列推断为 Arrow 字符串数组，`itertuples()` 仍会遍历 Arrow 数组；后续崩溃日志已指向该遍历路径，因此需要从数据创建处避开 Arrow 存储，仅替换 `to_dict()` 不足以避开它。此设置用于 BaoStock 返回结果，不更改进程全局 Pandas 配置或已有数据库数据，也不能单凭堆栈认定底层内存损坏的具体原因。

### 日线和复权因子的摘要读取

`scripts/base.py` 定义 `BaseStockData`，BaoStock 和 Tushare 的 `StockData` 均继承它，通过子类的 `source` 指定数据源。基类统一处理日期初始化、记录路径、JSONL 读写、摘要判断和成功进度写入；子类保留各自的 API 请求及下载流程。

基类的 `_get_data_covered_summary(data_type, refresh=False)` 统一判断同步方式。`data_type` 支持 `adj_factor/daily`，`source` 由实例确定。`refresh=True` 时不读取已有摘要，使用实例日期范围并重置股票断点，返回 `action="refresh"`；否则读取 `scripts/<source>/<data_type>_summary.jsonl` 的最后一条完整摘要对象。返回 `action` 和本次任务的 `summary`，由下载入口执行：

- 无摘要：`action="history"`，从 `2015-01-01` 补齐到昨天（T-1，自然日），股票记录数和索引从 0 开始。
- 状态不是 `completed`：`action="resume"`，沿用原日期范围、记录数和股票断点，将本次任务状态设为 `resume`。
- 状态为 `completed` 且昨天晚于 `end_date`：`action="incremental"`，从原截止日期的下一天补齐到昨天（T-1，自然日），重新从第一只股票开始，将本次任务状态设为 `incremental`。
- 状态为 `completed` 且截止日期已到昨天（T-1，自然日）或更晚：`action="skip"`。

优先完成未完成任务，完成后再次调用才判断新增日期。

`summary` 公共字段为 `start_date/end_date/status/recorded_count/next_index/last_code/record_date`。`recorded_count` 表示已成功记录的股票个数；`status` 使用 `syncing/resume/incremental/completed/failed`；`next_index` 从 0 开始；`last_code` 是连续成功记录的最后一只股票，没有则为 `null`。写入记录时更新 `record_date`。两种数据源均不生成或校验股票列表指纹。

在 `backend/` 目录调用：

```powershell
uv run python -c "from scripts.baostock.stock_data import StockData; print(StockData()._get_data_covered_summary('adj_factor'))"
uv run python -c "from scripts.tushare.stock_data import StockData; print(StockData()._get_data_covered_summary('daily'))"
```

文件不存在或没有完整记录时，按空摘要 `{}` 进入首次历史补齐分支；没有换行的末条记录不参与读取且不修改文件，其他损坏的 JSON 行会明确报错。

`<data_type>_progress.jsonl` 每行只记录 `code/start_date/end_date/record_date`，不记录 `rows`。摘要判断方法只读取摘要；Tushare 和 BaoStock 的日线、复权因子下载入口负责请求、入库、写入成功记录和推进摘要。两类数据分别使用 `daily_summary.jsonl/daily_progress.jsonl` 和 `adj_factor_summary.jsonl/adj_factor_progress.jsonl`，互不影响。日线沿用下述复权因子的状态处理与断点规则：首次下载和强制刷新初始状态为 `syncing`，断点续传为 `resume`，增量同步为 `incremental`；成功改为 `completed`，异常或手动中断在 `except` 中改为 `failed` 并重新抛出，`finally` 统一落盘；循环中只更新内存摘要。

日线命令示例（在 `backend/` 目录执行，基础资料需预先同步）：

```powershell
# 根据各自摘要进行历史补齐、断点恢复或增量下载
uv run python -m scripts.tushare.stock_data --data-type daily
uv run python -m scripts.baostock.stock_data --data-type daily

# 忽略摘要，重拉指定日期范围
uv run python -m scripts.tushare.stock_data --data-type daily --start-date 2026-01-01 --end-date 2026-11-01 --refresh
uv run python -m scripts.baostock.stock_data --data-type daily --start-date 2026-01-01 --end-date 2026-11-01 --refresh

# 下载流程格式检查
uv run --group dev isort --check-only scripts/baostock/stock_data.py scripts/tushare/stock_data.py
uv run --group dev black --check scripts/baostock/stock_data.py scripts/tushare/stock_data.py
```

Tushare 逐股下载会立即输出获取数据、入库的开始和完成标记；可捕获的异常会输出当前股票、阶段及异常堆栈，然后保存失败摘要并重新抛出。如果进程无堆栈直接退出，可在 PowerShell 中使用以下命令同时保存输出并启用 Python 致命错误诊断：

```powershell
uv run python -X faulthandler -u -m scripts.tushare.stock_data --data-type daily *> tushare_download.log
$LASTEXITCODE
```

日志位于当前目录的 `tushare_download.log`。最后的开始/完成标记用于区分数据获取和入库阶段；`faulthandler` 可记录部分底层崩溃的 Python 堆栈，但进程被强制终止时仍可能无法输出堆栈或保存摘要。

### 复权因子入库

Tushare 提供 `StockData(start_date, end_date).get_stock_adj_factor(ts_code)`，调用 `adj_factor` API 获取单只股票的复权因子，返回原始字段 `ts_code/trade_date/adj_factor` 的 DataFrame。日期来自实例，默认 `2015-01-01` 到昨天（T-1，自然日），请求时转为 `YYYYMMDD`。复用现有 Token 和服务地址，每次请求前等待 1 秒，每页最多 5000 条，通过 `offset` 继续分页；正常空结果返回带字段的空 DataFrame，接口异常直接抛出。此方法本身只获取数据。

在 `backend/` 目录调用（需配置 `TUSHARE_TOKEN`）：

```powershell
uv run python -c "from scripts.tushare.stock_data import StockData; print(StockData('2026-01-01', '2026-12-04').get_stock_adj_factor('600519.SH'))"
```

Tushare 的 `_save_stock_adj_factor(refresh=False)` 根据摘要判断结果执行下载。从 `tushare_stock_basic` 读取全部股票，按读取顺序去重后逐只执行。每只股票全部分页成功并提交数据库后，先追加 `adj_factor_progress.jsonl`，再更新内存摘要的记录数、下一索引和最后代码；正常空结果也记录为成功查询。启动时按同步方式写入一次 `syncing`、`resume` 或 `incremental` 摘要，结束时在 `finally` 中统一写入 `completed` 或 `failed` 摘要，不再逐股写入摘要。两个文件每次写入都同步到磁盘，追加前清理崩溃残留的未完成末行。

BaoStock 的 `_download_stock_data("adj_factor", refresh=False)` 使用基类的 `_get_data_covered_summary()` 判断下载范围和断点。从 `baostock_stock_basic` 筛选 `type="1"` 的股票，不按上市状态或上市、退市日期过滤，按读取顺序去重，不额外排序或计算股票列表指纹，逐只调用 `query_adjust_factor`。整个下载任务共用一次登录会话，每次请求前等待 1 秒；保留接口原始字段及 `YYYY-MM-DD` 日期，写入 `baostock_stock_adj_factor`。成功入库后记录进度并更新内存摘要，正常空结果同样推进断点；与 Tushare 一样仅在启动和 `finally` 中写入摘要，失败或手动中断时标记 `failed` 并停止。历史补齐、断点恢复、增量同步和 `--refresh` 语义与 Tushare 相同，记录文件位于 `scripts/baostock/`。

失败或手动中断时摘要标为 `failed` 并抛出异常，停止后续股票；未提交的股票下次从原索引重试。进程直接崩溃可能保留 `syncing`、`resume` 或 `incremental`，重启仍会恢复。两种数据源均直接从摘要的 `next_index` 恢复，不读取成功进度文件或校验列表变化；已入库但摘要尚未更新的股票会重新请求并幂等写入。未完成任务期间应保持基础资料列表不变，列表变化时使用 `--refresh` 重拉指定范围。

普通历史、断点、增量下载的日期以摘要判断结果为准；`--refresh` 则使用实例或命令行给出的日期范围，从第一只股票重新下载。未完成旧任务优先恢复，完成后再次执行命令才补新增日期。存储入口为 `postgre/stock_adj_factor.py`，启动下载前创建因子表，按主键更新，内容相同则跳过更新。

| 数据源 | 接口 | PostgreSQL 表 | 主键及原始字段 |
| --- | --- | --- | --- |
| Tushare | `adj_factor` | `public.tushare_stock_adj_factor` | 主键 `ts_code + trade_date`；字段 `adj_factor`，日期 `YYYYMMDD` |
| BaoStock | `query_adjust_factor` | `public.baostock_stock_adj_factor` | 主键 `code + dividOperateDate`；字段 `foreAdjustFactor/backAdjustFactor/adjustFactor`，日期 `YYYY-MM-DD` |

Tushare 返回逐交易日的复权因子；BaoStock 返回除权除息事件的因子，不展开为每日因子。这里只保留原始因子，不计算复权价格。

在 `backend/` 目录执行，需先同步对应数据源的基础资料：

```powershell
# Tushare 复权因子：根据摘要进行历史补齐、断点恢复或增量同步
uv run python -m scripts.tushare.stock_data --data-type adj_factor

# 强制重拉指定范围的因子
uv run python -m scripts.tushare.stock_data --data-type adj_factor --start-date 2026-01-01 --end-date 2026-11-01 --refresh

# BaoStock 复权因子：根据摘要进行历史补齐、断点恢复或增量同步，无需 Token
uv run python -m scripts.baostock.stock_data --data-type adj_factor

# BaoStock 强制重拉指定范围的因子
uv run python -m scripts.baostock.stock_data --data-type adj_factor --start-date 2026-01-01 --end-date 2026-11-01 --refresh
```

PostgreSQL 服务位于 `postgre/`：`models.py` 使用 SQLAlchemy 定义 `BaostockStockBasic` 和 `TushareStockBasic`；`connection.py` 统一加载数据库配置，创建并复用使用 psycopg 驱动的 SQLAlchemy Engine；`stock_basic.py` 的 `save_stock_basic(data, source="tushare")` 按 Model 建表和插入或更新。采集脚本只获取数据并调用存储服务。

在 `backend/.env` 或环境变量中配置以下内容，已有环境变量优先：

```dotenv
TUSHARE_TOKEN=你的Token
DATABASE_URL=postgresql://用户名:密码@localhost:5432/数据库名
```

数据库需提前创建，连接用户需有 `public` schema 的建表及表读写权限；连接串中的特殊字符需要 URL 编码。以 `backend/` 为运行目录，统一通过模块方式启动：

```powershell
uv sync
# Tushare：单独同步基础资料
uv run python -c "from scripts.tushare.stock_data import StockData; StockData()._save_stock_basic()"
# Tushare：从数据库读取股票列表并下载日线
uv run python -m scripts.tushare.stock_data
# BaoStock：单独同步基础资料
uv run python -c "from scripts.baostock.stock_data import StockData; StockData()._save_stock_basic()"
# BaoStock：从数据库筛选 type=1 的股票并下载日线
uv run python -m scripts.baostock.stock_data
```

首次写入自动创建表：Tushare 使用 `public.tushare_stock_basic`，以 `ts_code` 为主键；BaoStock 使用 `public.baostock_stock_basic`，以 `code` 为主键。Model 显式定义当前采集的原始字段，字段类型为 TEXT，与已有表兼容，保留股票代码前导零及原始日期字符串，缺失值写入 SQL NULL。本次输入按证券代码去重并保留最后一条；重复运行时插入新记录，仅在字段发生变化时更新已有记录，完全相同的记录跳过更新；未返回的历史记录保留。建表和写入处于同一事务，失败时整体回滚。增加或修改字段时，需同步修改 Model，并迁移已有表，自动建表不会修改已有表结构。BaoStock 无需配置 Tushare Token。

## 数据同步

`main.py` 启动 FastAPI 服务，默认监听 `127.0.0.1:8000`，接口文档位于 `/docs`，不通过命令执行策略。前端开发服务将 `/api` 请求代理到该端口。市场数据采集和存储位于 `market_data/`，`market_data/api.py` 提供手工测试用的行情同步工具接口，每项同步逻辑对应一个独立的 `sync_*` 函数。

数据源默认是 `tushare`，不支持 `auto` 或自动切换。目前 Tushare 同步接口尚未实现，默认调用会明确报错。现阶段使用免费的 BaoStock 测试时，必须显式传入 `source="baostock"`；日线和复权因子同步须指定 `start_date` 和 `end_date`。

复权因子和日线同步接受 `symbols`，传入股票列表时无需先同步 metadata，不传时从 `stock.parquet` 读取全量股票。`row_store.py` 仅保留 `save_adjust_factor()` 和 `save_daily_k_line()` 两个保存方法。保存格式沿用现有逻辑，重复运行按股票和日期去重；同步方法返回成功数、失败数、行数和失败详情。

### 手工调用行情工具

启动后访问 `http://127.0.0.1:8000/docs`，展开“行情工具（手工测试）”，点击对应接口的 **Try it out**，填写 JSON 后执行。这些接口直接同步并保存本地数据，不需要前端页面。

| 方法 | 路径 | 用途 | 请求参数 |
| --- | --- | --- | --- |
| POST | `/api/tools/market-data/sync/trade-dates` | 交易日历 | `source`、可选起止日期 |
| POST | `/api/tools/market-data/sync/stock-basic` | 证券基础资料 | `source` |
| POST | `/api/tools/market-data/sync/adjust-factor` | 复权因子 | `source`、必填起止日期、可选 `symbols` |
| POST | `/api/tools/market-data/sync/daily-k-line` | 未复权日线 | `source`、必填起止日期、可选 `symbols` |

例如，测试日线或复权因子同步时填写：

```json
{
  "source": "baostock",
  "start_date": "2026-07-13",
  "end_date": "2026-10-13",
  "symbols": ["sh.600519"]
}
```

交易日历的日期不传时，默认从 2000-01-01 同步到北京时间当年年末。基础资料请求可填写 `{"source": "baostock"}`。错误或缺失参数返回 422，尚未实现的 Tushare 同步返回 501，缺少本地基础资料等运行错误返回 400。逐股票同步的部分失败仍以成功响应返回，通过 `failed_count` 和 `failures` 查看详情。

请求会等待同步完成后返回；日线和复权因子仍按每次请求前等待 5 秒的规则执行，因此全量同步可能耗时较长。省略 `symbols` 前需先同步基础资料；显式传入时不能为空列表，代码格式为 `sh.600519`、`sz.000333` 等。

基础资料 metadata 已完成同步。BaoStock 的 `query_stock_basic()` 返回多种证券类型，`type` 包括股票、指数、其他、可转债和 ETF，统一写入 `stock.parquet`。

## 代码格式化

在当前目录执行：

```powershell
uv run --group dev isort .
uv run --group dev black .
```

数据 provider 使用 BaoStock 获取基础资料 metadata。BaoStock 使用 `query_stock_basic()` 获取包含 ETF 的证券基础列表，并保留接口的原始字段。BaoStock provider 通过通用的 `connect()` 生命周期方法建立匿名会话，底层调用 BaoStock SDK 的 `bs.login()`；这里不涉及用户名、密码、Token 或 API Key。metadata 行中会写入 `source` 和北京时间格式的 `ingest_time`。

metadata 可通过上述接口同步，也可从 `market_data.api` 导入 `sync_stock_basic`、`sync_trade_dates` 等函数直接调用。默认数据目录是系统用户目录下的 `.a-stock-data`，也可以用 `A_STOCK_DATA_ROOT` 覆盖。

交易日历已经按年份保存到 `{source}/metadata/trade_dates/<年份>.parquet`。证券基础资料按数据类型保存到 `{source}/metadata/stock_basic/stock.parquet`、`index.parquet` 和 `fund.parquet`，并按同步日期保存快照。

复权事件通过对应 provider 的 `fetch_adjust_factor()` 获取，并由 `market_data.api.sync_adjust_factor()` 写入 `{source}/row/adjust_factor/<股票代码>.parquet`；每只股票一个文件，使用 `code` 和 `dividOperateDate` 去重。

日线行情通过 `market_data.api.sync_daily_k_line()` 同步，写入 `{source}/row/k_line/<股票代码>.parquet`，每只股票一个文件，按 `code` 和 `trade_date` 去重。复权因子和日线均跨年份合并保存，重复同步更新同一文件。交易日历仍按年份保存。

复权因子和原始日线均按股票列表逐只采集和保存，每次请求前等待 5 秒，重新登录后的重试请求也一样。日期是否齐全及开始日期是否晚于结束日期由接口参数模型和 `sync_*` 检查。每次运行都重新请求整个股票列表，不读写进度文件。

当前已支持交易日历、证券基础资料、复权因子和未复权日线行情同步。日线行情字段以 `code`、`trade_date`、OHLC 为核心，并保留成交量、成交额和换手率（数据源提供时）。

## 目录与职责

```text
backend/
├── market_data/      # 行情采集、存储、读取与复权
├── factor_engine/    # 按价值、质量、成长、动量、风险、规模和流动性分类的因子计算
├── strategies/       # 每个策略独立定义、参数、股票池与筛选逻辑
│   ├── momentum/     # 动量
│   ├── mean_reversion/ # 均值回归
│   └── low_volatility/ # 低波动
├── tests/            # 按模块和策略目录组织测试
└── main.py           # 策略展示与参数预览 HTTP 服务
```

`factor_engine` 保留全部已有计算能力。各策略独立拥有 `definition.py`（默认参数、筛选定义、结果模型及股票和指数范围）、`strategy.py`（参数校验、展示信息与入口）和 `screening.py`（筛选计算）。回测也由各策略自己的 `backtest.py` 定义，不设置顶层公共回测目录；目前仅动量策略实现了周调仓研究回测。各级 `__init__.py` 只保留包说明，不定义或导出模块。

## 策略展示与参数

因子目录结构、已有能力、计算口径及导入路径见 [factor_engine/docs.md](factor_engine/docs.md)。

行情读取与复权位于 `market_data/adjustment.py`；各策略在自己的 `screening.py` 中读取行情、调用因子函数、预热窗口并汇总结果，不设置公共指标汇总模块。

每个策略统一通过 `run(values, *, preview=False)` 校验参数、组装筛选定义并执行筛选。FastAPI 展示与预览接口传入 `preview=True`，只返回展示信息、参数 JSON Schema、筛选定义和股票池，不读取行情或执行筛选。前端根据参数定义显示选择框、日期和阈值输入，并调用预览接口校验入参。无效参数返回 HTTP 422，未知策略返回 HTTP 404。预览不修改默认参数；参数只在当前页面有效。

展示接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/strategies` | 三个策略的展示信息 |
| GET | `/api/strategies/{id}` | 单个策略详情与默认参数 |
| POST | `/api/strategies/{id}/preview` | JSON 参数校验和规则预览 |
| POST | `/api/strategies/momentum/backtest` | 动量周调仓研究回测，返回指标、净值、决策与交易记录 |

策略 ID 为 `momentum`、`mean_reversion`、`low_volatility`。三个策略分别支持最低收益与 MA20 偏离、最高 MA20 偏离、最高波动率与回撤阈值。通用可选参数包括起止日期、数据源、复权方式和基准指数。比例 `0.15` 表示 15%。默认日期为历史示例，不自动切换到最新行情。各目录的 `strategy.run(values)` 保留独立筛选实现；动量回测使用下面单独定义的滚动规则，不使用整个回测区间的收益选股。

在仓库根目录也可执行 `scripts/dev.ps1`；通过 `-Port` 调整端口：

```powershell
.\scripts\dev.ps1 -Port 8000
```

股票池为各策略目录 `definition.py` 中的 `STOCK_NAMES`，指数仅作为基准。支持区间收益、最大回撤、区间日收益波动率、MA20／MA60 偏离、末日成交量比和超额收益，条件通过 `gte` / `lte` 按 AND 组合。超额收益 `0.05` 表示 5 个百分点，成交量比 `1` 表示一倍。

均线使用截至结束日期的历史数据预热，区间收益、回撤和波动率只使用所选区间，波动率不年化且不包含首日对区间前一天的收益。指标不足返回 `null`，不会通过依赖该指标的条件；空值排序放最后。基准须覆盖股票实际区间的起止日才能计算超额收益。每只股票返回实际日期、因子值、条件实际值和阈值。

## 验证

```powershell
uv run --group dev pytest
uv run --group dev isort .
uv run --group dev black .
```

测试结构与职责见 [tests/README.md](tests/README.md)。本地服务用于开发；前端生产部署需配置页面路由回退到 `index.html`，并将 `/api` 代理到后端服务。

## 动量周调仓回测

实现位于 [strategies/momentum/backtest.py](strategies/momentum/backtest.py)，只读取本地 BaoStock 行情，不自动同步，也不保存服务器端任务。前端回测页尚未接入此接口。

### 交易规则

- 股票池沿用动量策略配置的五只股票；默认本金 10 万元。
- 近 `lookback` 个交易日收益（默认 20 日）严格大于零，且收盘价不低于 MA20，按动量降序选前 `top_n` 只（默认 3 只）。动量相同时按代码排序。
- 每个自然周首个交易日开盘调仓，所有信号使用上一交易日收盘及更早数据。节假日以本地沪深300交易日期为准；区间从该范围内首次周调仓日开始。
- 每只入选股票目标占总资产的 `1 / top_n`，不足的名额留现金；落选清仓，保留股票也调整到目标权重。先卖后买，买入金额按可用现金缩减，不借款。
- 成交价采用后复权开盘价加减滑点，日末按后复权收盘价估值。期末不强制清仓，因此未计期末卖出费用。
- 默认双向佣金 0.03%、双向滑点 0.05%、卖出附加费用 0.05%。这些是固定研究假设，不代表历史真实税费，不含最低佣金。
- 无有效成交量时取消该次订单，持仓保留到下一次调仓；成交量空值按不可成交处理，结果包含每只股票缺失天数。缺价格或区间覆盖不足直接报错，不静默删除交易日。

### 对照与指标

所有组合采用同一本金、同一起止交易日和费用假设：

| 结果键 | 对照 |
| --- | --- |
| `momentum_weekly` | 动量选股，每周调仓 |
| `universe_hold` | 五股初始等额买入，此后持有 |
| `universe_weekly` | 五股每周恢复等权，不做动量筛选 |
| `initial_momentum_hold` | 仅首次动量选股，此后持有，保留未填满名额的现金 |
| `benchmark` | 沪深300价格指数，按首日开盘起算，不含分红与费用 |
| `cash` | 零利息现金 |

输出总收益、期末资产、年化收益、最大回撤、年化波动率和夏普。年化使用每年 252 个交易日；夏普使用零无风险收益，波动为零时返回 `null`。最大回撤包含初始本金至首日的损失。`strategy_excess_return` 为动量周调仓总收益减该对照总收益，单位为比例，例如 `0.10` 表示 10 个百分点。

四个股票组合还输出成交笔数、决策次数、费用、滑点金额、平均仓位，以及累计成交金额除初始本金的换手倍数（双向累计，不年化）。完整返回含每日资产、每周决策、交易和取消订单。
