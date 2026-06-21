from django.db import transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework import status
from .models import Product, Order, OrderItem, UserWallet, DailySalesReport
from .tasks import send_invoice_async, send_notification_async
from .tasks import process_orders_chunk, aggregate_batch_results
from django.contrib.auth.models import User
from django.core.cache import cache
import threading
import time
import json
from .distributed_lock import DistributedLock
from .logging_utils import monitor, log_event


MAX_CONCURRENT = 10
SEMAPHORE = threading.Semaphore(MAX_CONCURRENT)


# Register
@api_view(['POST'])
@permission_classes([AllowAny])
@monitor("register")
def register(request):
    username = request.data.get('username')
    password = request.data.get('password')
    balance  = request.data.get('balance', 1000)

    if not username or not password:
        return Response(
            {"error": "Username and password are required"},
            status=400
        )

    if User.objects.filter(username=username).exists():
        return Response(
            {"error": "Username already exists"},
            status=400
        )

    user = User.objects.create_user(username=username, password=password)
    UserWallet.objects.create(user=user, balance=balance)

    return Response({
        "message": f"User '{username}' created successfully",
        "balance": str(balance),
        "next":    "Login at /api/login/ to get your token"
    }, status=201)


# Products — Requirement 6: Distributed Caching
@api_view(['GET'])
@permission_classes([AllowAny])
def product_list(request):
    CACHE_KEY = 'product_list'
    CACHE_TTL = 300

    # Cache أولاً
    cached_products = cache.get(CACHE_KEY)
    if cached_products:
        log_event("cache_hit", key=CACHE_KEY)
        return Response({"source":   "cache","products": cached_products})

    with DistributedLock("cache:refresh:products", timeout=5) as lock:

        # تحقق مرة ثانية — قد يكون instance آخر جدّد الـ Cache أثناء انتظارنا
        cached_products = cache.get(CACHE_KEY)
        if cached_products:
            log_event("cache_hit_after_lock", key=CACHE_KEY)
            return Response({"source":   "cache","products": cached_products})

        log_event("cache_miss", key=CACHE_KEY)
        products = list(Product.objects.all().values('id', 'name', 'price', 'stock'))
        cache.set(CACHE_KEY, products, CACHE_TTL)

    return Response({"source":   "database","products": products})


# Place Order
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@monitor("place_order")
def place_order(request):

    # ---- Requirement 2: Semaphore ----
    acquired = SEMAPHORE.acquire(blocking=False)
    if not acquired:
        log_event("semaphore_rejected", available_slots=SEMAPHORE._value)
        return Response({"error": "Server is busy, please try again later"},status=503)

    try:
        time.sleep(0.1)

        product_id = request.data.get('product_id')
        quantity   = int(request.data.get('quantity', 1))
        user       = request.user

        # ---- Requirement 7: Distributed Lock ----
        with DistributedLock(f"product:{product_id}", timeout=10) as lock:

            if not lock.acquired:
                log_event("distributed_lock_rejected", resource=f"product:{product_id}")
                return Response({"error": "Product is being processed, try again"},status=429)

            # ---- Requirement 1: Race Condition ----
            with transaction.atomic():

                product = Product.objects.select_for_update().get(id=product_id)
                wallet  = UserWallet.objects.select_for_update().select_related('user').get(user=user)
                total   = product.price * quantity

                if product.stock < quantity:
                    log_event("insufficient_stock", product_id=product_id, requested=quantity, available=product.stock)
                    return Response({"error": f"Insufficient stock. Available: {product.stock}"},status=400)

                if wallet.balance < total:
                    log_event("insufficient_balance", required=str(total), available=str(wallet.balance))
                    return Response(
                        {
                            "error":     "Insufficient balance",
                            "required":  str(total),
                            "available": str(wallet.balance)
                        },
                        status=400
                    )

                product.stock   -= quantity
                product.version += 1
                product.save()

                # Requirement 6: Cache Invalidation
                cache.delete('product_list')
                log_event("cache_invalidated", key="product_list")

                wallet.balance -= total
                wallet.save()

                order = Order.objects.create(
                    user=user,
                    status='completed',
                    total_price=total
                )
                OrderItem.objects.create(
                    order=order,
                    product=product,
                    quantity=quantity,
                    unit_price=product.price
                )
                log_event("order_created", order_id=order.id, total=str(total))

        # ---- Requirement 3: Async Processing ----
        try:
            send_invoice_async.delay(order.id)
            send_notification_async.delay(order.id, wallet.user.email or 'user@example.com')
            log_event("celery_tasks_dispatched", order_id=order.id)
        except Exception:
            log_event("celery_dispatch_failed", order_id=order.id)
            

        return Response({
            "message":           "Order placed successfully",
            "order_id":          order.id,
            "total":             str(total),
            "remaining_balance": str(wallet.balance),
            "note":              "Invoice will be sent in the background"
        }, status=201)

    except Product.DoesNotExist:
        return Response({"error": "Product not found"}, status=404)
    except UserWallet.DoesNotExist:
        return Response({"error": "Wallet not found."}, status=404)
    except Exception as e:
        return Response({"error": str(e)}, status=500)
    finally:
        SEMAPHORE.release()

# Wallet
@api_view(['GET'])
@permission_classes([IsAuthenticated])
@monitor("wallet_balance")
def wallet_balance(request):
    try:
        wallet = UserWallet.objects.get(user=request.user)
        return Response({
            "username": request.user.username,
            "balance":  str(wallet.balance)
        })
    except UserWallet.DoesNotExist:
        return Response({"error": "Wallet not found"}, status=404)


# Semaphore Status
@api_view(['GET'])
@permission_classes([AllowAny])
@monitor("semaphore_status")
def semaphore_status(request):
    return Response({
        "max_concurrent_requests": MAX_CONCURRENT,
        "available_slots":         SEMAPHORE._value,
        "used_slots":              MAX_CONCURRENT - SEMAPHORE._value,
    })


# Requirement 4: Batch Processing — Celery Chunks
@api_view(['POST'])
@permission_classes([AllowAny])
@monitor("process_daily_sales_batch")
def process_daily_sales_batch(request):
    from celery import chord, group
    from datetime import date

    target_date = request.data.get('date', str(date.today()))
    CHUNK_SIZE  = 100

    # ---- Requirement 7: Distributed Lock ----
    with DistributedLock(f"batch:daily_sales:{target_date}", timeout=300) as lock:

        if not lock.acquired:
            log_event("batch_lock_rejected", date=target_date)
            return Response(
                {
                    "error": "Batch already running for this date",
                    "date":  target_date
                },
                status=429
            )

        order_ids = list(Order.objects.filter(created_at__date=target_date,status='completed').values_list('id', flat=True))

        if not order_ids:
            log_event("batch_no_orders", date=target_date)
            return Response({
                "message": "No completed orders found",
                "date":    target_date
            })

        chunks = [
            order_ids[i:i + CHUNK_SIZE]
            for i in range(0, len(order_ids), CHUNK_SIZE)
        ]
        log_event("batch_dispatched", date=target_date, total_orders=len(order_ids), chunks=len(chunks))

        result = chord(
            group(
                process_orders_chunk.s(chunk, target_date)
                for chunk in chunks
            )
        )(aggregate_batch_results.s(target_date))

        return Response({
            "message":    "Batch processing started in background",
            "date":       target_date,
            "total_ids":  len(order_ids),
            "chunks":     len(chunks),
            "chunk_size": CHUNK_SIZE,
            "task_id":    result.id,
            "note":       "Report saved automatically when all workers finish"
        }, status=202)


# Requirement 5: Load Balancer Status
@api_view(['GET'])
@permission_classes([AllowAny])
@monitor("load_balancer_status")
def load_balancer_status(request):
    return Response({
        "load_balancer": "Nginx",
        "strategy":      "Round Robin",
        "listen_port":   8090,
        "servers": [
            {"id": 1, "host": "127.0.0.1", "port": 8001, "status": "active"},
            {"id": 2, "host": "127.0.0.1", "port": 8002, "status": "active"},
            {"id": 3, "host": "127.0.0.1", "port": 8003, "status": "active"},
        ],
    })


# Requirement 6: Cache Status
@api_view(['GET'])
@permission_classes([AllowAny])
@monitor("cache_status")
def cache_status(request):
   
    cached = cache.get('product_list')

    return Response({
        "cache_backend": "Redis",
        "cache_key":     "product_list",
        "cache_status":  "HIT" if cached else "MISS",
        "ttl_seconds":   300,
        "items_cached":  len(cached) if cached else 0,
        "strategy":      "Cache Aside Pattern",
    })

# Requirement 8: ACID Transaction Integrity Test
@api_view(['POST'])
@permission_classes([AllowAny])
@monitor("acid_test")
def acid_test(request):
    from django.db import IntegrityError

    product = Product.objects.first()
    if not product:
        return Response({"error": "No products found"}, status=404)

    stock_before   = product.stock
    orders_before  = Order.objects.count()

    try:
        with transaction.atomic():
            # خصم المخزون
            product.stock -= 1
            product.save()

            # إنشاء طلب
            user  = request.user if request.user.is_authenticated else None
            if user:
                order = Order.objects.create(
                    user=user,
                    status='completed',
                    total_price=product.price
                )

            # أفشل عمداً — لإثبات Atomicity
            raise IntegrityError("Intentional failure to prove ACID Atomicity")

    except IntegrityError:
        pass  # الـ transaction أُلغيت تلقائياً

    # تحقق أن لا شيء تغيّر
    product.refresh_from_db()
    stock_after  = product.stock
    orders_after = Order.objects.count()

    return Response({
        "test":          "ACID Atomicity Proof",
        "stock_before":  stock_before,
        "stock_after":   stock_after,
        "stock_changed": stock_before != stock_after,
        "orders_before": orders_before,
        "orders_after":  orders_after,
        "order_created": orders_before != orders_after,
        "acid_passed":   stock_before == stock_after and orders_before == orders_after,
    })