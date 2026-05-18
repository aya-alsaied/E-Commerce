import threading, os, django

os.environ['DJANGO_SETTINGS_MODULE'] = 'myproject.settings'
django.setup()

from django.db import transaction
from store.models import Product
from django.contrib.auth.models import User
import time


def buy(product_id, results, index):
    """Each thread runs this function"""
    try:
        with transaction.atomic():
            p = Product.objects.select_for_update().get(id=product_id)
            if p.stock >= 1:
                p.stock -= 1
                p.version += 1
                p.save()
                results[index] = 'success'
            else:
                results[index] = 'out_of_stock'
    except Exception:
        results[index] = 'error'


# ===== Test =====
product, _ = Product.objects.get_or_create(name='Test Product',defaults={'price': 100, 'stock': 100})
product.stock = 100
product.save()

NUM = 100
results = [None] * NUM
threads = [threading.Thread(target=buy, args=(product.id, results, i)) for i in range(NUM)]

start = time.time()
for t in threads: t.start()
for t in threads: t.join()

product.refresh_from_db()
success = results.count('success')
expected = 100 - success

print(f"Successful purchases: {success}")
print(f"Actual stock:         {product.stock}")
print(f"Expected stock:       {expected}")
print(f"Result: {'PASS' if product.stock == expected else 'FAIL'}")
print(f"Time: {time.time()-start:.2f}s")