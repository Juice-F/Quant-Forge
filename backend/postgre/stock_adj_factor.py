import pandas as pd
from sqlalchemy import or_
from sqlalchemy.dialects.postgresql import insert

from postgre.connection import get_engine
from postgre.models import BaostockStockAdjFactor, TushareStockAdjFactor

_MODELS = {"baostock": BaostockStockAdjFactor, "tushare": TushareStockAdjFactor}

def create_stock_adj_factor_table(source):
    """创建对应数据源的复权因子表。"""
    with get_engine().begin() as connection:
        _MODELS[source].__table__.create(connection, checkfirst=True)


def save_stock_adj_factor(data, source, *, code=None):
    """按股票和日期保存接口原始复权因子。"""
    if data.empty:
        return
    table = _MODELS[source].__table__
    primary_keys = [column.name for column in table.primary_key.columns]
    statement = insert(table)
    updates = {column: statement.excluded[column] for column in data.columns if column not in primary_keys}
    statement = statement.on_conflict_do_update(
        index_elements=primary_keys,
        set_=updates,
        where=or_(*(table.c[column].is_distinct_from(value) for column, value in updates.items())),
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
