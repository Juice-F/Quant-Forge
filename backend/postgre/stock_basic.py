import pandas as pd
from sqlalchemy import inspect, or_, select
from sqlalchemy.dialects.postgresql import insert

from postgre.connection import get_engine
from postgre.models import BaostockStockBasic, TushareStockBasic

_MODELS = {"baostock": BaostockStockBasic, "tushare": TushareStockBasic}


def load_stock_basic(source):
    """从数据库读取已同步的基础资料，表不存在或为空时提示先同步。"""
    table = _MODELS[source].__table__
    primary_key = next(iter(table.primary_key.columns))
    message = f"{table.fullname} 不存在或为空，请先同步基础资料"

    with get_engine().connect() as connection:
        if not inspect(connection).has_table(table.name, schema=table.schema):
            raise RuntimeError(message)
        data = pd.read_sql(select(table).order_by(primary_key), connection)
    if data.empty:
        raise RuntimeError(message)
    return data


def save_stock_basic(data, source):
    """按证券代码插入或更新基础资料，字段未变化时跳过更新。"""
    if data.empty:
        raise ValueError("证券基础资料不能为空")
    table = _MODELS[source].__table__
    primary_keys = [column.name for column in table.primary_key.columns]

    statement = insert(table)
    updates = {column: statement.excluded[column] for column in data.columns if column not in primary_keys}
    statement = (
        statement.on_conflict_do_update(
            index_elements=primary_keys,
            set_=updates,
            where=or_(*(table.c[column].is_distinct_from(value) for column, value in updates.items())),
        )
        if updates
        else statement.on_conflict_do_nothing(index_elements=primary_keys)
    )
    data = data.drop_duplicates(subset=primary_keys, keep="last")
    rows = data.astype(object).where(pd.notna(data), None).to_dict(orient="records")
    # 建表和全部写入在同一事务中，失败时整体回滚。
    with get_engine().begin() as connection:
        table.create(connection, checkfirst=True)
        connection.execute(statement, rows)
