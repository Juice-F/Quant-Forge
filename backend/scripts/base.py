import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path


class BaseStockData:
    """股票采集的公共日期、摘要判断和进度文件读写。"""

    def __init__(self, start_date=None, end_date=None):
        start = date.fromisoformat(start_date) if start_date else date(2015, 1, 1)
        end = date.fromisoformat(end_date) if end_date else date.today() - timedelta(days=1)
        if start > end:
            raise ValueError("start_date 不能晚于 end_date")
        self.start_date = start.isoformat()
        self.end_date = end.isoformat()

    def _get_record_path(self, data_type, record_type):
        return Path(__file__).resolve().parent / self.source / f"{data_type}_{record_type}.jsonl"

    @staticmethod
    def _read_jsonl(path):
        if not path.exists():
            return
        with path.open("rb") as file:
            for line_number, line in enumerate(file, start=1):
                if not line.endswith(b"\n"):
                    break
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except (ValueError, UnicodeDecodeError) as exc:
                    raise ValueError(f"{path}:{line_number} 不是有效的 JSON 记录") from exc
                if not isinstance(record, dict):
                    raise ValueError(f"{path}:{line_number} 必须是 JSON 对象")
                yield record

    @staticmethod
    def _append_jsonl(path, record):
        """追加完整记录并落盘，先移除崩溃遗留的未完成末行。"""
        line = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
        with path.open("a+b") as file:
            file.seek(0, os.SEEK_END)
            offset = file.tell()
            while offset:
                file.seek(offset - 1)
                if file.read(1) == b"\n":
                    break
                offset -= 1
            file.truncate(offset)
            file.seek(0, os.SEEK_END)
            file.write(line)
            file.flush()
            os.fsync(file.fileno())

    def _get_data_covered_summary(self, data_type, refresh=False):
        """选择强制刷新、历史下载、断点同步、增量补齐或跳过。"""
        if data_type not in ("adj_factor", "daily"):
            raise ValueError(f"不支持的数据类型：{data_type}")
        if refresh:
            return {
                "action": "refresh",
                "summary": {
                    "start_date": self.start_date,
                    "end_date": self.end_date,
                    "status": "syncing",
                    "recorded_count": 0,
                    "next_index": 0,
                    "last_code": None,
                },
            }
        summary = {}
        for record in self._read_jsonl(self._get_record_path(data_type, "summary")):
            summary = record
        yesterday = date.today() - timedelta(days=1)
        if not summary:
            action = "history"
            start_date = date(2015, 1, 1)
        elif summary["status"] != "completed":
            return {"action": "resume", "summary": {**summary, "status": "resume"}}
        elif yesterday > date.fromisoformat(summary["end_date"]):
            action = "incremental"
            start_date = date.fromisoformat(summary["end_date"]) + timedelta(days=1)
        else:
            return {"action": "skip", "summary": summary}

        summary = {
            "start_date": start_date.isoformat(),
            "end_date": yesterday.isoformat(),
            "status": "incremental" if action == "incremental" else "syncing",
            "recorded_count": 0,
            "next_index": 0,
            "last_code": None,
        }
        return {"action": action, "summary": summary}

    def _record_summary(self, data_type, summary, status):
        summary["status"] = status
        summary["record_date"] = datetime.now().astimezone().isoformat()
        self._append_jsonl(self._get_record_path(data_type, "summary"), summary)

    def _record_progress(self, data_type, code, start_date, end_date):
        self._append_jsonl(
            self._get_record_path(data_type, "progress"),
            {
                "code": code,
                "start_date": start_date,
                "end_date": end_date,
                "record_date": datetime.now().astimezone().isoformat(),
            },
        )
