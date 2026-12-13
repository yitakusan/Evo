"""托盘负责轮转日志，窗口和记录子进程通过各自的消息队列转发。"""

import faulthandler
import logging
import sys
from contextlib import contextmanager
from logging.handlers import QueueHandler, RotatingFileHandler

import recording_log


class FaultLogHandler(RotatingFileHandler):
    """faulthandler 记住的是文件描述符，轮转时必须在关闭前解绑、打开后重新绑定。"""

    _bound = False

    def enable_faults(self):
        try:
            faulthandler.enable(file=self.stream, all_threads=True)
            self._bound = True
        except (OSError, RuntimeError, ValueError) as exc:
            self.stream.write(f"无法开启崩溃日志：{exc}\n")
            self.flush()

    def _unbind(self):
        if self._bound:
            faulthandler.disable()
            self._bound = False

    def doRollover(self):
        self._unbind()
        try:
            super().doRollover()
        finally:
            if self.stream is None:  # 例如旧备份被占用导致改名失败
                self.stream = self._open()
            self.enable_faults()

    def close(self):
        self._unbind()
        super().close()


def setup_logging(log_dir):
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("evo")
    logger.setLevel(logging.INFO)
    if any(isinstance(h, FaultLogHandler) for h in logger.handlers):
        return logger
    handler = FaultLogHandler(log_dir / "evo.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.addHandler(handler)
    handler.enable_faults()

    recording_log.configure(log_dir)
    if sys.stdout is not None:  # 用源码运行时同时打印到终端；打包后没有终端
        logger.addHandler(logging.StreamHandler(sys.stdout))
    return logger


@contextmanager
def forward_logs(queue, kind):
    """QueueHandler 在发送前格式化异常，避免把不能序列化的 traceback 放进队列。"""
    class Forwarder(QueueHandler):
        def enqueue(self, record):
            self.queue.put((kind, record))

    logger = logging.getLogger("evo")
    previous = logger.level
    handler = Forwarder(queue)
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    try:
        yield
    finally:
        logger.removeHandler(handler)
        handler.close()
        logger.setLevel(previous)
