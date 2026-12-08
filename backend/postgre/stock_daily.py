from datetime import date

import pandas as pd
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from postgre.connection import get_engine
from postgre.models import BaostockStockDaily, TushareStockDaily

_MODELS = {"baostock": BaostockStockDaily, "tushare": TushareStockDaily}

def create_stock_daily_table(source):
    """创建对应数据源的日线表。"""
    with get_engine().begin() as connection:
        _MODELS[source].__table__.create(connection, checkfirst=True)


def load_stock_daily_ranges(source):
    """按股票读取日线表的实际日期范围，统一返回 YYYY-MM-DD。"""
    table = _MODELS[source].__table__
    code_column, date_column = table.primary_key.columns
    statement = select(code_column, func.min(date_column), func.max(date_column)).group_by(code_column)
    with get_engine().connect() as connection:
        rows = connection.execute(statement).all()
    return {
        code: (date.fromisoformat(start).isoformat(), date.fromisoformat(end).isoformat()) for code, start, end in rows
    }


def save_stock_daily(data, source, *, code=None):
    """按代码和日期写入未复权日线。"""
    if data.empty:
        return
    if source == "baostock" and not data["adjustflag"].eq("3").all():
        raise ValueError("baostock_stock_daily 仅保存未复权日 K 线（adjustflag=3）")

    table = _MODELS[source].__table__
    primary_keys = [column.name for column in table.primary_key.columns]
    statement = insert(table)
    updates = {column: statement.excluded[column] for column in data.columns if column not in primary_keys}
    statement = statement.on_conflict_do_update(
        index_elements=primary_keys,
        set_=updates,
        where=(
            or_(*(table.c[column].is_distinct_from(value) for column, value in updates.items()))
            if source == "tushare"
            else None
        ),
    )
    data = data.drop_duplicates(subset=primary_keys, keep="last")
    columns = list(data.columns)
    rows = []
    for values in data.itertuples(index=False, name=None):
        row = {}
        for column, value in zip(columns, values, strict=True):
            row[column] = None if pd.isna(value) else str(value)
        rows.append(row)
    if code is not None and any(row[primary_keys[0]] != code for row in rows):
        raise ValueError("返回数据的股票代码与请求不一致")
    with get_engine().begin() as connection:
        # 参数独立传递，保留原有 exec_driver_sql 入库路径。
        sql = str(statement.compile(dialect=connection.dialect, column_keys=columns))
        connection.exec_driver_sql(sql, rows)
