"""本机面板异常诊断。沿用面板的来源检查和表单口令，不上传。"""

import logging
import re
import threading
import time
from collections import deque

from flask import request

log = logging.getLogger("evo")
MAX_BODY = 16 * 1024
MAX_REPORTS = 30


def register(app):
    reports = deque()
    lock = threading.Lock()

    @app.errorhandler(500)
    def panel_error(error):
        # Flask 把未处理的异常包在 InternalServerError 里。保留 HTTP 响应，不记录请求参数。
        cause = error.original_exception
        log.error("面板请求出错：%s %s", request.method, request.endpoint, exc_info=cause)
        return error

    @app.before_request
    def limit_report():
        if request.endpoint == "page_error":
            request.max_content_length = MAX_BODY  # 在 security_checks 读取表单前限制大小

    @app.post("/page-error")
    def page_error():
        with lock:
            now = time.monotonic()
            while reports and now - reports[0] >= 60:
                reports.popleft()
            if len(reports) >= MAX_REPORTS:
                return "", 429
            reports.append(now)

        def clean(key, limit):
            value = request.form.get(key, "").replace(app.config["TOKEN"], "***")
            value = re.sub(r"[?#]\S+", "", value)
            value = re.sub(r"""(?i)\b(password|token|cookie|secret|authorization)\b["']?[\s:=]+.*""", r"\1=***", value)
            return " ".join(value.split())[:limit]

        log.error("页面脚本出错：%s %s %s %s", clean("page", 80), clean("kind", 20),
                  clean("message", 400), clean("location", 600))
        return "", 204
