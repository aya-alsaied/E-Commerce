"""
data_integrity_stress_test.py
يُثبت: 100 عملية شراء متزامنة → المخزون الفعلي = المتوقع
"""
import threading
import os
import django
import time

os.environ['DJANGO_SETTINGS_MODULE'] = 'myproject.settings'
django.setup()

from django.db import transaction
from store.models import Product, UserWallet
from django.contrib.auth.models import User


def buy(product_id, user_id, results, index):
    try:
        with transaction.atomic():
            from store.models import Product, UserWallet, Order, OrderItem

            product = Product.objects.select_for_update().get(id=product_id)
            wallet  = UserWallet.objects.select_for_update().get(user_id=user_id)

            if product.stock < 1:
                results[index] = 'out_of_stock'
                return

            if wallet.balance < product.price:
                results[index] = 'insufficient_balance'
                return

            product.stock   -= 1
            product.version += 1
            product.save()

            wallet.balance -= product.price
            wallet.save()

            order = Order.objects.create(
                user_id=user_id, status='completed', total_price=product.price
            )
            OrderItem.objects.create(
                order=order, product=product, quantity=1, unit_price=product.price
            )

            results[index] = 'success'
    except Exception as e:
        results[index] = f'error: {e}'


# ===== الاختبار =====
NUM_USERS = 100

product = Product.objects.get(id=1)
user    = User.objects.get(username='testuser')

product.stock = NUM_USERS  # نضع مخزوناً يساوي عدد المستخدمين بالضبط
product.save()

wallet = UserWallet.objects.get(user=user)
wallet.balance = 999999
wallet.save()

results = [None] * NUM_USERS
threads = [
    threading.Thread(target=buy, args=(product.id, user.id, results, i))
    for i in range(NUM_USERS)
]

print("=" * 55)
print(f"Stress Test — {NUM_USERS} concurrent purchases")
print("=" * 55)

start = time.time()
for t in threads: t.start()
for t in threads: t.join()
elapsed = time.time() - start

product.refresh_from_db()
success = results.count('success')
expected_stock = NUM_USERS - success

print(f"Successful purchases: {success}")
print(f"Actual stock:         {product.stock}")
print(f"Expected stock:       {expected_stock}")
print(f"Time:                 {elapsed:.2f}s")
print(f"Errors:                {sum(1 for r in results if r and 'error' in str(r))}")
print("=" * 55)

if product.stock == expected_stock:
    print("DATA INTEGRITY: PASS ")
    print("No data loss under 100 concurrent users")
else:
    print("DATA INTEGRITY: FAIL ")

print("=" * 55)