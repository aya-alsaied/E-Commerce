import json
from collections import defaultdict

LOG_FILE = "logs/structured.log"

events_by_type = defaultdict(list)

with open(LOG_FILE, encoding="utf-8") as f:
    for line in f:
        try:
            record = json.loads(line.strip())
            events_by_type[record["event"]].append(record)
        except json.JSONDecodeError:
            continue

print("=" * 65)
print("Structured Log Analysis Report")
print("=" * 65)

# أبطأ التوابع
completed_events = {k: v for k, v in events_by_type.items() if k.endswith("_completed")}

print("\n--- Average Duration per Endpoint (ms) ---")
for event, records in sorted(completed_events.items()):
    durations = [r["duration_ms"] for r in records if "duration_ms" in r]
    if durations:
        avg = sum(durations) / len(durations)
        mx  = max(durations)
        print(f"{event:35s} count={len(durations):4d}  avg={avg:8.2f}ms  max={mx:8.2f}ms")

# الرفض والأخطاء
print("\n--- Rejections & Failures ---")
for key in ["semaphore_rejected", "distributed_lock_rejected", "batch_lock_rejected",
            "insufficient_stock", "insufficient_balance"]:
    count = len(events_by_type.get(key, []))
    if count:
        print(f"{key:35s} count={count}")

# الـ Cache
print("\n--- Cache Behavior ---")
hits  = len(events_by_type.get("cache_hit", [])) + len(events_by_type.get("cache_hit_after_lock", []))
miss  = len(events_by_type.get("cache_miss", []))
total = hits + miss
if total:
    print(f"Cache Hits:  {hits} ({hits/total*100:.1f}%)")
    print(f"Cache Miss:  {miss} ({miss/total*100:.1f}%)")

print("=" * 65)