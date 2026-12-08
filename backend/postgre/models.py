from sqlalchemy import Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class BaostockStockBasic(Base):
    """BaoStock 全部证券的原始基础资料。"""

    __tablename__ = "baostock_stock_basic"
    __table_args__ = {"schema": "public"}

    code: Mapped[str] = mapped_column(Text, primary_key=True)  # 证券代码，带交易所前缀，如 sh.600519。
    code_name: Mapped[str | None] = mapped_column(Text)  # 证券简称。
    ipoDate: Mapped[str | None] = mapped_column(Text)  # 上市日期，格式 YYYY-MM-DD。
    outDate: Mapped[str | None] = mapped_column(Text)  # 退市日期，格式 YYYY-MM-DD；未退市通常为空字符串。
    type: Mapped[str | None] = mapped_column(Text)  # 证券类型：1 股票，2 指数，3 其他，4 可转债，5 ETF。
    status: Mapped[str | None] = mapped_column(Text)  # 上市状态：1 上市，0 退市。


class BaostockStockDaily(Base):
    """BaoStock 未复权日 K 线，保留接口原始字段和数值字符串。"""

    __tablename__ = "baostock_stock_daily"
    __table_args__ = {"schema": "public"}

    code: Mapped[str] = mapped_column(Text, primary_key=True)  # 证券代码，与 date 共同构成联合主键。
    date: Mapped[str] = mapped_column(Text, primary_key=True)  # 交易日期，格式 YYYY-MM-DD。
    open: Mapped[str | None] = mapped_column(Text)  # 当日开盘价，单位：元。
    high: Mapped[str | None] = mapped_column(Text)  # 当日最高价，单位：元。
    low: Mapped[str | None] = mapped_column(Text)  # 当日最低价，单位：元。
    close: Mapped[str | None] = mapped_column(Text)  # 当日收盘价，单位：元。
    preclose: Mapped[str | None] = mapped_column(Text)  # 前一交易日收盘价，单位：元。
    volume: Mapped[str | None] = mapped_column(Text)  # 当日成交量，股票单位：股。
    amount: Mapped[str | None] = mapped_column(Text)  # 当日成交额，单位：元。
    adjustflag: Mapped[str | None] = mapped_column(Text)  # 复权标志：1 后复权，2 前复权，3 不复权；本表仅存 3。
    turn: Mapped[str | None] = mapped_column(Text)  # 换手率，单位：%；如 1.5 表示 1.5%。
    tradestatus: Mapped[str | None] = mapped_column(Text)  # 当日交易状态：1 正常交易，0 停牌。
    pctChg: Mapped[str | None] = mapped_column(Text)  # 涨跌幅，单位：%；（收盘价 / 前收盘价 - 1）× 100。
    peTTM: Mapped[str | None] = mapped_column(Text)  # 滚动市盈率：总市值 / 最近四个季度归母净利润之和。
    pbMRQ: Mapped[str | None] = mapped_column(Text)  # 市净率：总市值 / 最近一期归母净资产。
    psTTM: Mapped[str | None] = mapped_column(Text)  # 滚动市销率：总市值 / 最近四个季度营业收入之和。
    pcfNcfTTM: Mapped[str | None] = mapped_column(Text)  # 滚动市现率：总市值 / 最近四个季度现金流量净额之和。
    isST: Mapped[str | None] = mapped_column(Text)  # 是否为 ST 股票：1 是，0 否。


class BaostockStockAdjFactor(Base):
    """BaoStock 除权除息事件的原始复权因子，不是逐交易日因子。"""

    __tablename__ = "baostock_stock_adj_factor"
    __table_args__ = {"schema": "public"}

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    dividOperateDate: Mapped[str] = mapped_column(Text, primary_key=True)  # 除权除息日期 YYYY-MM-DD。
    foreAdjustFactor: Mapped[str | None] = mapped_column(Text)  # 前复权因子。
    backAdjustFactor: Mapped[str | None] = mapped_column(Text)  # 后复权因子。
    adjustFactor: Mapped[str | None] = mapped_column(Text)  # 本次除权除息因子。


class TushareStockBasic(Base):
    """Tushare 股票基础资料，与当前采集字段保持一致。"""

    __tablename__ = "tushare_stock_basic"
    __table_args__ = {"schema": "public"}

    ts_code: Mapped[str] = mapped_column(Text, primary_key=True)  # Tushare 股票代码，带交易所后缀，如 600519.SH。
    symbol: Mapped[str | None] = mapped_column(Text)  # 不带交易所后缀的股票代码，如 600519；保留前导零。
    name: Mapped[str | None] = mapped_column(Text)  # 股票简称。
    area: Mapped[str | None] = mapped_column(Text)  # 所属地域。
    industry: Mapped[str | None] = mapped_column(Text)  # 所属行业。
    fullname: Mapped[str | None] = mapped_column(Text)  # 公司全称。
    market: Mapped[str | None] = mapped_column(Text)  # 市场板块，如主板、创业板、科创板。
    list_status: Mapped[str | None] = mapped_column(Text)  # 上市状态：L 上市，D 退市，P 暂停上市。
    list_date: Mapped[str | None] = mapped_column(Text)  # 上市日期，格式 YYYYMMDD。
    delist_date: Mapped[str | None] = mapped_column(Text)  # 退市日期，格式 YYYYMMDD；未退市时可能为空。
    is_hs: Mapped[str | None] = mapped_column(Text)  # 沪深港通标的标识：N 否，H 沪股通，S 深股通。
    act_name: Mapped[str | None] = mapped_column(Text)  # 实际控制人名称。
    act_ent_type: Mapped[str | None] = mapped_column(Text)  # 实际控制人企业性质。


class TushareStockDaily(Base):
    """Tushare 未复权日线，保留原始字段和单位，数值以字符串存储。"""

    __tablename__ = "tushare_stock_daily"
    __table_args__ = {"schema": "public"}

    ts_code: Mapped[str] = mapped_column(Text, primary_key=True)  # 股票代码，如 600519.SH，与交易日期构成联合主键。
    trade_date: Mapped[str] = mapped_column(Text, primary_key=True)  # 交易日期，格式 YYYYMMDD。
    open: Mapped[str | None] = mapped_column(Text)  # 当日开盘价，单位：元。
    high: Mapped[str | None] = mapped_column(Text)  # 当日最高价，单位：元。
    low: Mapped[str | None] = mapped_column(Text)  # 当日最低价，单位：元。
    close: Mapped[str | None] = mapped_column(Text)  # 当日收盘价，单位：元。
    pre_close: Mapped[str | None] = mapped_column(Text)  # 昨收价（除权价），单位：元，按 Tushare 原始口径保留。
    change: Mapped[str | None] = mapped_column(Text)  # 当日涨跌额，单位：元。
    pct_chg: Mapped[str | None] = mapped_column(Text)  # 当日涨跌幅，单位：%，基于除权后的昨收价计算。
    vol: Mapped[str | None] = mapped_column(Text)  # 当日成交量，单位：手。
    amount: Mapped[str | None] = mapped_column(Text)  # 当日成交额，单位：千元。


class TushareStockAdjFactor(Base):
    """Tushare 逐交易日的原始复权因子。"""

    __tablename__ = "tushare_stock_adj_factor"
    __table_args__ = {"schema": "public"}

    ts_code: Mapped[str] = mapped_column(Text, primary_key=True)
    trade_date: Mapped[str] = mapped_column(Text, primary_key=True)  # YYYYMMDD。
    adj_factor: Mapped[str | None] = mapped_column(Text)
