import redis
import logging

logger = logging.getLogger(__name__)

# اتصال  Redis
redis_client = redis.Redis(
    host='localhost',
    port=6379,
    db=2,  
    decode_responses=True
)


class DistributedLock:

    def __init__(self, key, timeout=10, blocking=False):
       
        self.key      = f"lock:{key}"
        self.timeout  = timeout
        self.blocking = blocking
        self.acquired = False
        self._lock    = None

    def __enter__(self):
        self._lock = redis_client.lock(
            self.key,
            timeout=self.timeout,
            blocking=self.blocking,
            blocking_timeout=5
        )
        self.acquired = self._lock.acquire(blocking=self.blocking)
        if self.acquired:
            logger.info(f"[LOCK] Acquired: {self.key}")
            print(f"[LOCK] Acquired: {self.key}")  
        else:
            logger.warning(f"[LOCK] Failed to acquire: {self.key}")
            print(f"[LOCK] Failed: {self.key}")    
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.acquired and self._lock:
            try:
                self._lock.release()
                logger.info(f"[LOCK] Released: {self.key}")
                print(f"[LOCK] Released: {self.key}")  
            except Exception:
                pass 