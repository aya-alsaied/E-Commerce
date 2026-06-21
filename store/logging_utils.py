import logging
import time
import json
import functools
import uuid

# Logger مخصص يكتب لملف منفصل بصيغة JSON
logger = logging.getLogger("structured")
logger.setLevel(logging.INFO)

handler = logging.FileHandler("logs/structured.log", encoding="utf-8")
handler.setFormatter(logging.Formatter("%(message)s")) 
logger.addHandler(handler)


def log_event(event_type, **kwargs):
  
    record = {
        "timestamp": time.time(),
        "event": event_type,
        **kwargs
    }
    logger.info(json.dumps(record, ensure_ascii=False))


def monitor(event_name):

    def decorator(func):
        @functools.wraps(func)
        def wrapper(request, *args, **kwargs):
            from django.db import connection

            request_id = str(uuid.uuid4())[:8]
            queries_before = len(connection.queries)
            start = time.time()

            log_event(
                f"{event_name}_started",
                request_id=request_id,
                method=request.method,
            )

            try:
                response = func(request, *args, **kwargs)
                duration_ms = round((time.time() - start) * 1000, 2)
                queries_count = len(connection.queries) - queries_before

                log_event(
                    f"{event_name}_completed",
                    request_id=request_id,
                    duration_ms=duration_ms,
                    status_code=response.status_code,
                    query_count=queries_count,
                    success=response.status_code < 400,
                )
                return response

            except Exception as e:
                duration_ms = round((time.time() - start) * 1000, 2)
                log_event(
                    f"{event_name}_failed",
                    request_id=request_id,
                    duration_ms=duration_ms,
                    error=str(e),
                    success=False,
                )
                raise
        return wrapper
    return decorator