"""录像日志：托盘进程写两份，记录进程通过现有队列把日志交给托盘。"""

import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler

logger = logging.getLogger("evo.recording")


def configure(log_dir):
    """保留向父 logger 传播，evo.log 里也能按时间对照。没用录像时不创建空文件。"""
    for old in logger.handlers[:]:
        if old.name == "evo.recording":
            logger.removeHandler(old)
            old.close()
    handler = RotatingFileHandler(log_dir / "recording.log", maxBytes=1_000_000, backupCount=3,
                                  encoding="utf-8", delay=True)
    handler.name = "evo.recording"
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.addHandler(handler)


def snapshot(version, source, read_load):
    """两种 OBS 都在开录后量一次。只读这几项，绝不记录设置字典、OBS 控制口令或环境变量。"""
    def report():
        try:
            load = read_load()
        except Exception:  # noqa: BLE001  性能计数器读不到也要记下其余环境，不写可能带路径的异常
            load = None
        os_version = sys.platform
        if sys.platform == "win32":
            os_version = "Windows " + ".".join(map(str, sys.getwindowsversion().platform_version))
        logger.info("录像：开录时电脑：Evo %s，%s，%s，%s 个逻辑处理器；%s",
                    version, source, os_version, os.cpu_count() or "未知",
                    load or "内存、显存读不到")

    # 初次读显存约 0.5 秒，不让采集循环等它。
    try:
        threading.Thread(target=report, name="开录时的电脑环境", daemon=True).start()
    except RuntimeError:
        logger.warning("录像：开录时无法启动环境检查线程")
