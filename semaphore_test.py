import threading
import urllib.request
import urllib.error
import json
import time


# الخطوة 1: احصل على التوكن 

def get_token(username, password):
    data = json.dumps({"username": username,"password": password}).encode('utf-8')

    req = urllib.request.Request('http://127.0.0.1:8000/api/login/',data=data,headers={'Content-Type': 'application/json'},method='POST')
    with urllib.request.urlopen(req) as response:
        result = json.loads(response.read())
        return result['access']



#  الخطوة 2: إرسال طلب شراء مع التوكن

def send_request(token, results, index):
    try:
        data = json.dumps({
            "product_id": 1,
            "quantity":   1,
        }).encode('utf-8')

        req = urllib.request.Request(
            'http://127.0.0.1:8000/api/orders/',
            data=data,
            headers={
                'Content-Type':  'application/json',
                'Authorization': f'Bearer {token}',  # التوكن
            },
            method='POST'
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            results[index] = ('200', response.read())

    except urllib.error.HTTPError as e:
        results[index] = (str(e.code), b'rejected')
    except Exception as ex:
        results[index] = ('error', str(ex))



# الخطوة 3: تشغيل الاختبار

print("Getting token...")
TOKEN = get_token('testuser', 'test123')
print(f"Token received")

# أعد تعيين المخزون قبل الاختبار
import os, django
os.environ['DJANGO_SETTINGS_MODULE'] = 'myproject.settings'
django.setup()
from store.models import Product
p = Product.objects.get(id=1)
p.stock = 100
p.save()
print(f"Stock reset to 100")

NUM_THREADS = 100
results = [None] * NUM_THREADS
threads = [
    threading.Thread(target=send_request, args=(TOKEN, results, i))
    for i in range(NUM_THREADS)
]

start = time.time()
for t in threads: t.start()
for t in threads: t.join()

success  = sum(1 for r in results if r and r[0] == '200')
rejected = sum(1 for r in results if r and r[0] == '503')
errors   = sum(1 for r in results if r and r[0] == 'error')
other    = sum(1 for r in results if r and r[0] not in ('200', '503', 'error'))

print(f"\nSucceeded:  {success}")
print(f"Rejected:   {rejected}  - Semaphore rejected with 503")
print(f"Errors:     {errors}")
print(f"Other:      {other}")
print(f"Time:       {time.time()-start:.2f}s")
print(f"Result: {'PASS' if rejected > 0 else 'FAIL'}")