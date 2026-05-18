from django.db import transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework import status
from .models import Product, Order, OrderItem, UserWallet, DailySalesReport
from .tasks import send_invoice_async, send_notification_async
from .tasks import process_orders_chunk, aggregate_batch_results
from django.contrib.auth.models import User
import threading
import time


MAX_CONCURRENT = 10
SEMAPHORE = threading.Semaphore(MAX_CONCURRENT)


# Register

@api_view(['POST'])
@permission_classes([AllowAny])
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


# Products

@api_view(['GET'])
@permission_classes([AllowAny])
def product_list(request):
    products = Product.objects.all().values('id', 'name', 'price', 'stock')
    return Response(list(products))


# Place Order

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def place_order(request):
    """
    Requirement 1: select_for_update  → Race Condition protection
    Requirement 2: Semaphore          → Capacity control
    Requirement 3: .delay()           → Async background processing
    Requirement 5: Nginx              → Real Load Balancing (port 80)
    Payment:       UserWallet         → Balance check
    """

    #Requirement 2: Semaphore 
    acquired = SEMAPHORE.acquire(blocking=False)
    if not acquired:
        return Response({"error": "Server is busy, please try again later"},status=503)

    try:
        time.sleep(0.1)

        product_id = request.data.get('product_id')
        quantity   = int(request.data.get('quantity', 1))
        user       = request.user

        #Requirement 1: Race Condition + Payment in one atomic transaction
        with transaction.atomic():

            product = Product.objects.select_for_update().get(id=product_id)
            wallet  = UserWallet.objects.select_for_update().get(user=user)
            total   = product.price * quantity

            if product.stock < quantity:
                return Response({"error": f"Insufficient stock. Available: {product.stock}"},status=400)

            if wallet.balance < total:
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

        #Requirement 3: Async Processing
        try:
            send_invoice_async.delay(order.id)
            send_notification_async.delay(order.id, user.email or 'user@example.com')
        except Exception:
            pass

        # Requirement 5: Nginx adds X-Served-By header automatically
        # showing which Django instance handled this request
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
        return Response({"error": "Wallet not found. Contact admin."}, status=404)
    except Exception as e:
        return Response({"error": str(e)}, status=500)
    finally:
        SEMAPHORE.release()


# Wallet

@api_view(['GET'])
@permission_classes([IsAuthenticated])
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
def semaphore_status(request):
    return Response({
        "max_concurrent_requests": MAX_CONCURRENT,
        "available_slots":         SEMAPHORE._value,
        "used_slots":              MAX_CONCURRENT - SEMAPHORE._value,
    })


# Requirement 4: Batch Processing — Celery Chunks

@api_view(['POST'])
@permission_classes([AllowAny])
def process_daily_sales_batch(request):
    from celery import chord, group
    from datetime import date

    target_date = request.data.get('date', str(date.today()))
    CHUNK_SIZE  = 100

    order_ids = list(
        Order.objects.filter(
            created_at__date=target_date,
            status='completed'
        ).values_list('id', flat=True)
    )

    if not order_ids:
        return Response({"message": "No completed orders found","date":    target_date})

    chunks = [
        order_ids[i:i + CHUNK_SIZE]
        for i in range(0, len(order_ids), CHUNK_SIZE)
    ]

    result = chord(
        group(
            process_orders_chunk.s(chunk, target_date)
            for chunk in chunks
        )
    )(aggregate_batch_results.s(target_date))

    return Response({
        "message":"Batch processing started in background",
        "date": target_date,
        "total_ids": len(order_ids),
        "chunks": len(chunks),
        "chunk_size": CHUNK_SIZE,
        "task_id": result.id,
        "note": "Report saved automatically when all workers finish"
    }, status=202)


# Requirement 5: Load Balancer Status
# Nginx handles the actual distribution
# This endpoint shows the Nginx configuration info

@api_view(['GET'])
@permission_classes([AllowAny])
def load_balancer_status(request):
   
    return Response({
        "load_balancer": "Nginx",
        "strategy": "Round Robin",
        "listen_port": 8090,
        "justification": (
            "Round Robin suits e-commerce because requests are "
            "similar in cost. Least Connections would be better "
            "for varying workloads but adds complexity."
        ),
        "servers": [
            {"id": 1, "host": "127.0.0.1", "port": 8001, "status": "active"},
            {"id": 2, "host": "127.0.0.1", "port": 8002, "status": "active"},
            {"id": 3, "host": "127.0.0.1", "port": 8003, "status": "active"},
        ],
        "note": (
            "X-Served-By header in each response shows "
            "which Django instance handled the request"
        )
    })