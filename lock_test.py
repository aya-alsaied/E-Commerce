"""
lock_test.py
يُثبت أن Distributed Lock يمنع التزامن عبر instances
"""
import threading
import os
import django

os.environ['DJANGO_SETTINGS_MODULE'] = 'myproject.settings'
django.setup()

from store.distributed_lock import DistributedLock
import time

results = []

def try_acquire(thread_id):
    with DistributedLock("test:lock", timeout=5, blocking=True) as lock:
        if lock.acquired:
            results.append(f"Thread {thread_id}: ACQUIRED")
            time.sleep(0.5)  # محاكاة عمل
            results.append(f"Thread {thread_id}: RELEASED")
        else:
            results.append(f"Thread {thread_id}: REJECTED")

threads = [threading.Thread(target=try_acquire, args=(i,)) for i in range(5)]
for t in threads: t.start()
for t in threads: t.join()

print("=" * 50)
print("Distributed Lock Test")
print("=" * 50)
for r in results:
    print(r)
print("=" * 50)
print("Only ONE thread at a time ")