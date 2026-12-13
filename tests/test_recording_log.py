"""录像日志：子进程和面板都写两份，开录时读环境不阻塞，只记录允许的字段。"""

import logging
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

import _bootstrap

_bootstrap.ensure_path(_bootstrap.CODE)
import evo_logging
import recording_log


def forwarded():
    """模拟记录进程，先收队列再挂文件（实际运行时文件只在托盘进程打开）。"""
    queue = Queue()
    ready, release = Event(), Event()

    def slow():
        ready.set()
        if not release.wait(3):
            raise TimeoutError
        return "可用内存 6 GB，显存 1 GB"

    def failed():
        raise OSError("不应泄露的诊断内容")

    with evo_logging.forward_logs(queue, "recording"):
        recording_log.logger.info("录像：开始")
        recording_log.snapshot("0.1", "内置 OBS", slow)
        try:
            assert ready.wait(3) and queue.qsize() == 1
        finally:
            release.set()
        records = [queue.get(timeout=3), queue.get(timeout=3)]
        recording_log.snapshot("0.1", "OBS", failed)
        records.append(queue.get(timeout=3))
    assert all(kind == "recording" and record.name == "evo.recording" for kind, record in records)
    assert queue.empty()
    return [record for _, record in records]


def main():
    records = forwarded()
    assert "内置 OBS" in records[1].getMessage() and "显存 1 GB" in records[1].getMessage()
    assert "读不到" in records[2].getMessage() and "不应泄露" not in records[2].getMessage()
    print("✅ 两种录制策略的开录快照，慢查询不阻塞，读不到也有环境记录")
    parent, child = logging.getLogger("evo"), recording_log.logger
    with TemporaryDirectory() as temp, patch.object(parent, "handlers", []), patch.object(child, "handlers", []):
        folder = Path(temp)
        main_log = logging.FileHandler(folder / "evo.log", encoding="utf-8")
        parent.addHandler(main_log)
        old_level = parent.level
        try:
            parent.setLevel(logging.INFO)
            recording_log.configure(folder)
            recording_log.configure(folder)
            parent.info("普通日志")
            path = folder / "recording.log"
            assert not path.exists()
            for record in records:
                logging.getLogger(record.name).handle(record)
            child.warning("录像：面板检测")
            text = path.read_text(encoding="utf-8")
            main_text = (folder / "evo.log").read_text(encoding="utf-8")
            assert "普通日志" not in text and "普通日志" in main_text
            for output in (text, main_text):
                assert output.count("录像：开始") == output.count("面板检测") == 1
                assert output.count("开录时电脑") == 2
            print("✅ 主日志与录像日志分别保留两处的录像消息，普通日志不串入，重复配置不重复写")
            handler, = child.handlers
            assert handler.backupCount == 3 and handler.maxBytes == 1_000_000
            handler.maxBytes = 1
            for i in range(5):
                child.info("轮换 %s", i)
            assert sorted(p.name for p in folder.glob("recording.log*")) == [
                "recording.log", "recording.log.1", "recording.log.2", "recording.log.3"]
            assert "轮换 4" in path.read_text(encoding="utf-8")
            assert "轮换 1" in (folder / "recording.log.3").read_text(encoding="utf-8")
            print("✅ 录像日志按大小单独轮换，保留三份备份")
        finally:
            parent.setLevel(old_level)
            for handler in child.handlers + parent.handlers:
                handler.close()
    return True


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
