import os, django
os.environ['DJANGO_SETTINGS_MODULE'] = 'myproject.settings'
django.setup()

from django.db import transaction, IntegrityError
from store.models import Product, Order, OrderItem
from django.contrib.auth.models import User

print("=" * 55)
print("ACID Atomicity Test")
print("=" * 55)

product = Product.objects.first()
user    = User.objects.get(username='testuser')

stock_before  = product.stock
orders_before = Order.objects.count()

print(f"Before: stock={stock_before}, orders={orders_before}")
print("Running transaction that will FAIL intentionally...")

try:
    with transaction.atomic():
        # خطوة 1: خصم المخزون
        product.stock -= 1
        product.save()
        print(f"  Step 1: Stock deducted → {product.stock}")

        # خطوة 2: إنشاء طلب
        order = Order.objects.create(
            user=user,
            status='completed',
            total_price=product.price
        )
        print(f"  Step 2: Order created - #{order.id}")

        # خطوة 3: فشل عمدي
        print("  Step 3: INTENTIONAL FAILURE!")
        raise IntegrityError("Simulated payment failure")

except IntegrityError as e:
    print(f"  Transaction rolled back: {e}")

# تحقق من النتيجة
product.refresh_from_db()
stock_after  = product.stock
orders_after = Order.objects.count()

print()
print(f"After:  stock={stock_after}, orders={orders_after}")
print()
print("=" * 55)

if stock_before == stock_after and orders_before == orders_after:
    print("ACID PASS — Nothing changed despite partial execution")
    print(f"  Stock:  {stock_before} - {stock_after} (unchanged)")
    print(f"  Orders: {orders_before} - {orders_after} (unchanged)")
else:
    print("ACID FAIL — Partial update occurred!")
    print(f"  Stock:  {stock_before} - {stock_after}")
    print(f"  Orders: {orders_before} - {orders_after}")

print("=" * 55)