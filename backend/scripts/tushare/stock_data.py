import argparse
import os
import traceback
from pathlib import Path
from time import sleep

import pandas as pd
import tushare as ts
from dotenv import load_dotenv

from postgre.stock_adj_factor import create_stock_adj_factor_table, save_stock_adj_factor
from postgre.stock_basic import load_stock_basic, save_stock_basic
from postgre.stock_daily import create_stock_daily_table, save_stock_daily
from scripts.base import BaseStockData


class StockData(BaseStockData):
    source = "tushare"

    BASIC_FIELDS = (
        "ts_code,symbol,name,area,industry,fullname,market,"
        "list_status,list_date,delist_date,is_hs,act_name,act_ent_type"
    )
    DAILY_FIELDS = "ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount"
    ADJ_FACTOR_FIELDS = "ts_code,trade_date,adj_factor"

    def __init__(self, start_date=None, end_date=None):
        load_dotenv(Path(__file__).resolve().parents[2] / ".env")
        super().__init__(start_date, end_date)

    @staticmethod
    def _create_client():
        """基础资料、日线和复权因子共用现有 Token、服务地址配置。"""
        token = os.getenv("TUSHARE_TOKEN")
        if not token:
            raise ValueError("请在 backend/.env 或环境变量中设置 TUSHARE_TOKEN")
        pro = ts.pro_api(token)
        return pro

    def _save_stock_basic(self):
        """获取上市、退市和暂停上市股票的基础资料，写入 PostgreSQL 并返回 DataFrame。"""
        pro = self._create_client()
        pages = []
        limit = 5000
        for list_status in ("L", "D", "P"):
            offset = 0
            while True:
                data = pro.query(
                    "stock_basic",
                    exchange="",
                    list_status=list_status,
                    fields=self.BASIC_FIELDS,
                    limit=limit,
                    offset=offset,
                )
                if data is None or data.empty:
                    break
                pages.append(data)
                if len(data) < limit:
                    break
                offset += len(data)
        if not pages:
            raise RuntimeError("Tushare 返回的股票列表为空")
        data = pd.concat(pages, ignore_index=True).drop_duplicates("ts_code").reset_index(drop=True)
        save_stock_basic(data, source="tushare")
        return data

    def get_stock_adj_factor(self, ts_code):
        """分页请求单只股票在实例日期范围内的原始复权因子，返回 DataFrame。"""
        return self._get_stock_data(ts_code, "adj_factor", self.ADJ_FACTOR_FIELDS)

    def get_stock_daily(self, ts_code):
        """分页请求单只股票在实例日期范围内的未复权日线，返回 DataFrame。"""
        return self._get_stock_data(ts_code, "daily", self.DAILY_FIELDS)

    def _get_stock_data(self, ts_code, data_type, fields):
        pro = self._create_client()
        pages = []
        limit = 5000
        offset = 0
        while True:
            sleep(1.5)
            data = pro.query(
                data_type,
                ts_code=ts_code,
                start_date=self.start_date.replace("-", ""),
                end_date=self.end_date.replace("-", ""),
                fields=fields,
                limit=limit,
                offset=offset,
            )
            if data is None or not set(fields.split(",")).issubset(data.columns):
                raise RuntimeError(f"Tushare {data_type} 返回无效响应")
            if data.empty:
                break
            pages.append(data)
            if len(data) < limit:
                break
            offset += len(data)
        if not pages:
            return pd.DataFrame(columns=fields.split(","), dtype=object)
        return pd.concat(pages, ignore_index=True)

    def _download_stock_data(self, data_type, refresh=False):
        """按摘要逐股下载日线或复权因子，入库后记录成功区间和股票断点。"""
        create_table, save_data, fields = {
            "daily": (create_stock_daily_table, save_stock_daily, self.DAILY_FIELDS),
            "adj_factor": (create_stock_adj_factor_table, save_stock_adj_factor, self.ADJ_FACTOR_FIELDS),
        }[data_type]
        plan = self._get_data_covered_summary(data_type, refresh=refresh)
        if plan["action"] == "skip":
            print(f"Tushare {data_type} 已同步到目标日期，跳过下载", flush=True)
            return plan

        summary = plan["summary"]
        stocks = load_stock_basic(source=self.source)
        codes = stocks["ts_code"].drop_duplicates().tolist()
        start_date, end_date = summary["start_date"], summary["end_date"]
        downloader = type(self)(start_date, end_date)

        status = summary["status"]
        self._record_summary(data_type, summary, status)
        code = None
        try:
            create_table(source=self.source)
            for index in range(summary["next_index"], len(codes)):
                code = codes[index]
                print(f"[{index + 1}/{len(codes)}] {data_type} {code} {start_date} ~ {end_date}", flush=True)
                
                data = downloader._get_stock_data(code, data_type, fields)
                save_data(data, source=self.source, code=code)
                self._record_progress(data_type, code, start_date, end_date)
                
                summary["recorded_count"] += 1
                summary["next_index"] = index + 1
                summary["last_code"] = code
            status = "completed"
        except (Exception, KeyboardInterrupt):
            status = "failed"
            print(f"Tushare {data_type} 中断：code={code}", flush=True)
            traceback.print_exc()
            raise
        finally:
            self._record_summary(data_type, summary, status)
        print(f"Tushare {data_type} 同步完成：{summary['recorded_count']} 只股票", flush=True)

    def _save_stock_daily(self, refresh=False):
        """根据摘要下载未复权日线并写入 PostgreSQL，支持强制刷新。"""
        return self._download_stock_data("daily", refresh=refresh)

    def _save_stock_adj_factor(self, refresh=False):
        """按摘要恢复股票断点，逐股下载、入库并顺序记录成功区间。"""
        return self._download_stock_data("adj_factor", refresh=refresh)


def main():
    parser = argparse.ArgumentParser(description="断点下载 Tushare 股票日线或复权因子并写入 PostgreSQL")
    parser.add_argument("--data-type", choices=("daily", "adj_factor"), default="daily", help="默认 daily 日线")
    parser.add_argument("--start-date", help="强制刷新开始日期 YYYY-MM-DD，默认 2015-01-01")
    parser.add_argument("--end-date", help="强制刷新结束日期 YYYY-MM-DD，默认昨天（T-1）")
    parser.add_argument("--refresh", action="store_true", help="忽略摘要断点，从头重新下载指定日期范围")
    args = parser.parse_args()
    stock_data = StockData(args.start_date, args.end_date)
    if args.data_type == "adj_factor":
        stock_data._save_stock_adj_factor(refresh=args.refresh)
    else:
        stock_data._save_stock_daily(refresh=args.refresh)


if __name__ == "__main__":
    main()
