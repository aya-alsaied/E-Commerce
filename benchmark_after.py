"""
benchmark_after.py
يقيس بعد التحسين — حذف الاستعلام الزائد
"""
import os, django, time
os.environ['DJANGO_SETTINGS_MODULE'] = 'myproject.settings'
django.setup()

from django.db import transaction, connection
from store.models import Product, Order, OrderItem, UserWallet
from django.contrib.auth.models import User
from django.conf import settings

settings.DEBUG = True

product = Product.objects.get(id=1)
product.stock = 1000
product.save()

user_obj = User.objects.get(username='testuser')
wallet_obj = UserWallet.objects.get(user=user_obj)
wallet_obj.balance = 999999
wallet_obj.save()

print("=" * 55)
print("AFTER Optimization — Step-by-Step Timing")
print("=" * 55)

connection.queries_log.clear()
total_start = time.time()

with transaction.atomic():

    t1 = time.time()
    product = Product.objects.select_for_update().get(id=1)
    step1 = time.time() - t1
    print(f"Step 1 - Lock product:           {step1*1000:.2f}ms")

    t2 = time.time()
    # التحسين: select_related يجلب user مع wallet في استعلام واحد
    wallet = UserWallet.objects.select_for_update().select_related('user').get(user=user_obj)
    step2 = time.time() - t2
    print(f"Step 2 - Lock wallet+user (merged): {step2*1000:.2f}ms")

    t4 = time.time()
    product.stock -= 1
    product.save()
    step4 = time.time() - t4
    print(f"Step 3 - Save product:           {step4*1000:.2f}ms")

    t5 = time.time()
    wallet.balance -= product.price
    wallet.save()
    step5 = time.time() - t5
    print(f"Step 4 - Save wallet:            {step5*1000:.2f}ms")

    t6 = time.time()
    order = Order.objects.create(user=wallet.user, status='completed', total_price=product.price)
    OrderItem.objects.create(order=order, product=product, quantity=1, unit_price=product.price)
    step6 = time.time() - t6
    print(f"Step 5 - Create order+item:      {step6*1000:.2f}ms")

total_elapsed = time.time() - total_start
num_queries   = len(connection.queries)

print("=" * 55)
print(f"Total time:       {total_elapsed*1000:.2f}ms")
print(f"Total queries:    {num_queries}")
print("=" * 55)