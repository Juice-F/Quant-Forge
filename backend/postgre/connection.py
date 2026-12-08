import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


@lru_cache(maxsize=1)
def get_engine():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("请在 backend/.env 或环境变量中设置 PostgreSQL 连接串 DATABASE_URL")
    url = make_url(database_url)
    url = url.set(drivername="postgresql+psycopg")
    return create_engine(url, connect_args={"connect_timeout": 10}, pool_pre_ping=True)
