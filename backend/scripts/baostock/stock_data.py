import argparse
from contextlib import contextmanager
from time import sleep

import baostock as bs
import pandas as pd

from postgre.stock_adj_factor import create_stock_adj_factor_table, save_stock_adj_factor
from postgre.stock_basic import load_stock_basic, save_stock_basic
from postgre.stock_daily import create_stock_daily_table, save_stock_daily
from scripts.base import BaseStockData


class StockData(BaseStockData):
    source = "baostock"

    DAILY_FIELDS = (
        "date,code,open,high,low,close,preclose,volume,amount,adjustflag,turn,"
        "tradestatus,pctChg,peTTM,pbMRQ,psTTM,pcfNcfTTM,isST"
    )
    ADJ_FACTOR_FIELDS = "code,dividOperateDate,foreAdjustFactor,backAdjustFactor,adjustFactor"

    @contextmanager
    def _session(self):
        result = bs.login()
        if result.error_code != "0":
            raise RuntimeError(f"BaoStock 登录失败：{result.error_code} {result.error_msg}")
        try:
            yield
        finally:
            bs.logout()

    @staticmethod
    def _read_result(result):
        rows = []
        while result.error_code == "0" and result.next():
            rows.append(result.get_row_data())
        if result.error_code != "0":
            raise RuntimeError(f"BaoStock 查询失败：{result.error_code} {result.error_msg}")
        columns = pd.Index(result.fields, dtype=object)
        return pd.DataFrame(rows, columns=columns, dtype=object)

    def _save_stock_basic(self):
        """获取 BaoStock 全部证券基础资料并写入 PostgreSQL。"""
        with self._session():
            data = self._read_result(bs.query_stock_basic())
        if data.empty:
            raise RuntimeError("BaoStock 返回的证券列表为空")
        save_stock_basic(data, source="baostock")

    def _download_stock_data(self, data_type, refresh=False):
        """按摘要逐股下载日线或复权因子，入库后记录成功区间和股票断点。"""
        create_table, save_data, fields = {
            "daily": (create_stock_daily_table, save_stock_daily, self.DAILY_FIELDS),
            "adj_factor": (create_stock_adj_factor_table, save_stock_adj_factor, self.ADJ_FACTOR_FIELDS),
        }[data_type]
        plan = self._get_data_covered_summary(data_type, refresh=refresh)
        if plan["action"] == "skip":
            print(f"BaoStock {data_type} 已同步到目标日期，跳过下载", flush=True)
            return plan

        summary = plan["summary"]
        stocks = load_stock_basic(source=self.source)
        codes = stocks.loc[stocks["type"] == "1", "code"].drop_duplicates().tolist()
        start_date, end_date = summary["start_date"], summary["end_date"]

        status = summary["status"]
        self._record_summary(data_type, summary, status)
        try:
            create_table(source=self.source)
            with self._session():
                for index in range(summary["next_index"], len(codes)):
                    code = codes[index]
                    print(f"[{index + 1}/{len(codes)}] {data_type} {code} {start_date} ~ {end_date}", flush=True)
                    sleep(1)
                    if data_type == "daily":
                        result = bs.query_history_k_data_plus(
                            code,
                            fields,
                            start_date=start_date,
                            end_date=end_date,
                            frequency="d",
                            adjustflag="3",
                        )
                    else:
                        result = bs.query_adjust_factor(code, start_date=start_date, end_date=end_date)
                    data = self._read_result(result)
                    save_data(data, source=self.source, code=code)
                    self._record_progress(data_type, code, start_date, end_date)
                    summary["recorded_count"] += 1
                    summary["next_index"] = index + 1
                    summary["last_code"] = code
            status = "completed"
        except (Exception, KeyboardInterrupt):
            status = "failed"
            raise
        finally:
            self._record_summary(data_type, summary, status)
        print(f"BaoStock {data_type} 同步完成：{summary['recorded_count']} 只股票", flush=True)

    def _save_stock_daily(self, refresh=False):
        """根据摘要下载未复权日线并写入 PostgreSQL，支持强制刷新。"""
        return self._download_stock_data("daily", refresh=refresh)

    def _save_stock_adj_factor(self, refresh=False):
        """根据摘要下载复权因子并写入 PostgreSQL，支持强制刷新。"""
        return self._download_stock_data("adj_factor", refresh=refresh)


def main():
    parser = argparse.ArgumentParser(description="断点下载 BaoStock 股票日线或复权因子并写入 PostgreSQL")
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
