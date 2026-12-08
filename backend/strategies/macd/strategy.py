"""MACD 日线下载与指标计算；不同数据源、日期范围分别缓存。"""

import argparse
import os
import re
from datetime import datetime
from pathlib import Path

import baostock as bs
import pandas as pd
import tushare
from dotenv import load_dotenv


class MACDStrategy:
    def __init__(self, code, start_date, end_date, source="tushare"):
        if source not in {"tushare", "baostock"}:
            raise ValueError("source 只支持 tushare 或 baostock")
        self.stock_code = code.upper()
        if not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", self.stock_code):
            raise ValueError("股票代码格式应为 600519.SH、000001.SZ 等")
        if source == "baostock" and self.stock_code.endswith(".BJ"):
            raise ValueError("BaoStock 不支持北交所股票，请选择 tushare")
        self.start_date = datetime.strptime(start_date.replace("-", ""), "%Y%m%d").strftime("%Y%m%d")
        self.end_date = datetime.strptime(end_date.replace("-", ""), "%Y%m%d").strftime("%Y%m%d")
        if self.start_date > self.end_date:
            raise ValueError("开始日期不能晚于结束日期")
        self.source = source
        self.short_period = 12
        self.long_period = 26
        self.signal_period = 9

    @property
    def csv_path(self) -> Path:
        filename = f"{self.stock_code}_{self.source}_{self.start_date}_{self.end_date}_daily.csv"
        return Path(__file__).resolve().parent / filename

    def load_df_data(self, refresh=False) -> pd.DataFrame:
        if self.csv_path.exists() and not refresh:
            return (
                pd.read_csv(self.csv_path, dtype=str, keep_default_na=False)
                if self.source == "baostock"
                else pd.read_csv(self.csv_path)
            )

        df = self._download_tushare() if self.source == "tushare" else self._download_baostock()
        if df.empty:
            raise ValueError(
                f"{self.source} 未返回 {self.stock_code} 在 {self.start_date} 至 {self.end_date} 的日线，"
                "请检查交易日期、接口权限或数据源；未保存空文件"
            )
        # 下载失败或无数据时不覆盖缓存，避免下一次把失败结果当作有效行情。
        temporary_path = self.csv_path.with_suffix(".csv.tmp")
        df.to_csv(temporary_path, index=False)
        temporary_path.replace(self.csv_path)
        return df

    def _download_tushare(self) -> pd.DataFrame:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env")
        token = os.getenv("TUSHARE_TOKEN")
        if not token:
            raise ValueError("请在 backend/.env 或环境变量中设置 TUSHARE_TOKEN")
        pro = tushare.pro_api(token)
        return pro.daily(
            ts_code=self.stock_code,
            start_date=self.start_date,
            end_date=self.end_date,
        )

    def _download_baostock(self) -> pd.DataFrame:
        login = bs.login()
        if login.error_code != "0":
            raise RuntimeError(f"BaoStock 登录失败：{login.error_msg}")
        try:
            code, exchange = self.stock_code.split(".")
            result = bs.query_history_k_data_plus(
                f"{exchange.lower()}.{code}",
                "date,code,open,high,low,close,preclose,volume,amount,pctChg",
                start_date=datetime.strptime(self.start_date, "%Y%m%d").strftime("%Y-%m-%d"),
                end_date=datetime.strptime(self.end_date, "%Y%m%d").strftime("%Y-%m-%d"),
                frequency="d",
                adjustflag="3",
            )
            rows = []
            while result.error_code == "0" and result.next():
                rows.append(result.get_row_data())
            if result.error_code != "0":
                raise RuntimeError(f"BaoStock 日线下载失败：{result.error_msg}")
            return pd.DataFrame(rows, columns=result.fields)
        finally:
            bs.logout()

    def get_macd(self, close):
        ema_short = pd.Series(close).ewm(span=self.short_period, adjust=False).mean()
        ema_long = pd.Series(close).ewm(span=self.long_period, adjust=False).mean()

        dif = ema_short - ema_long
        dea = dif.ewm(span=self.signal_period, adjust=False).mean()

        macd_bar = (dif - dea) * 2

        return dif.values, dea.values, macd_bar.values


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="下载日线并计算 MACD")
    parser.add_argument("--source", choices=("tushare", "baostock"), default="tushare")
    parser.add_argument("--code", default="600519.SH")
    parser.add_argument("--start-date", default="2024-01-01")
    parser.add_argument("--end-date", default="2026-11-01")
    parser.add_argument("--refresh", action="store_true", help="忽略现有缓存，重新下载")
    args = parser.parse_args()
    macd_strategy = MACDStrategy(args.code, args.start_date, args.end_date, source=args.source)
    df = macd_strategy.load_df_data(refresh=args.refresh)
    date_column = "date" if args.source == "baostock" else "trade_date"
    print(
        f"{args.source}: {len(df)} 条日线，实际日期 {df[date_column].min()} 至 {df[date_column].max()}，文件：{macd_strategy.csv_path}"
    )

    close_series_all = pd.Series(pd.to_numeric(df["close"]).values, index=df[date_column]).sort_index()
    dif_all, dea_all, macd_bar_all = macd_strategy.get_macd(close_series_all.values)

    dif_series = pd.Series(dif_all, index=close_series_all.index)
    dea_series = pd.Series(dea_all, index=close_series_all.index)
    macd_bar_series = pd.Series(macd_bar_all, index=close_series_all.index)
