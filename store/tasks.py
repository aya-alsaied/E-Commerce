import logging
import time
from decimal import Decimal
from celery import shared_task
from .logging_utils import log_event


logger = logging.getLogger(__name__)


@shared_task
def process_orders_chunk(order_ids, target_date):

   #منفصل بالطلبات chunk كل يعالج  worker

    from .models import Order

    start = time.time()

    total_revenue = Decimal('0')
    total_orders  = 0

    for order_id in order_ids:
        try:
            order = Order.objects.get(id=order_id, status='completed')
            total_revenue += order.total_price
            total_orders  += 1
        except Order.DoesNotExist:
            pass

    duration_ms = round((time.time() - start) * 1000, 2)

    logger.info(f"[BATCH] Chunk done: {total_orders} orders, revenue: {total_revenue}")
    log_event(
        "batch_chunk_processed",
        date=target_date,
        orders=total_orders,
        revenue=str(total_revenue),
        duration_ms=duration_ms,
    )

    return {
        "total_orders":  total_orders,
        "total_revenue": str(total_revenue),
        "date":          target_date
    }


@shared_task
def aggregate_batch_results(results, target_date):

    #Workers يجمع النتائج في تقرير واحد بعد انتهاء كل

    from .models import DailySalesReport

    start = time.time()

    total_orders  = sum(r['total_orders'] for r in results)
    total_revenue = sum(Decimal(r['total_revenue']) for r in results)

    DailySalesReport.objects.update_or_create(
        date=target_date,
        defaults={
            'total_orders':  total_orders,
            'total_revenue': total_revenue,
        }
    )

    duration_ms = round((time.time() - start) * 1000, 2)

    logger.info(f"[BATCH] Final: {total_orders} orders, revenue: {total_revenue}")
    log_event(
        "batch_aggregated",
        date=target_date,
        total_orders=total_orders,
        total_revenue=str(total_revenue),
        chunks_count=len(results),
        duration_ms=duration_ms,
    )

    return {
        "total_orders":  total_orders,
        "total_revenue": str(total_revenue),
        "date":          target_date
    }


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_invoice_async(self, order_id: int):
    start = time.time()
    try:
        logger.info(f"[CELERY] Generating invoice for order #{order_id}")
        time.sleep(2)
        logger.info(f"[CELERY] Invoice sent for order #{order_id}")

        duration_ms = round((time.time() - start) * 1000, 2)
        log_event("invoice_sent", order_id=order_id, duration_ms=duration_ms)

        return {"status": "success", "order_id": order_id}
    except Exception as exc:
        log_event("invoice_failed", order_id=order_id, error=str(exc))
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3)
def send_notification_async(self, order_id: int, user_email: str):
    start = time.time()
    try:
        logger.info(f"[CELERY] Sending notification for order #{order_id}")
        time.sleep(1)
        logger.info(f"[CELERY] Notification sent to {user_email}")

        duration_ms = round((time.time() - start) * 1000, 2)
        log_event("notification_sent", order_id=order_id, email=user_email, duration_ms=duration_ms)

        return {"status": "success", "order_id": order_id}
    except Exception as exc:
        log_event("notification_failed", order_id=order_id, error=str(exc))
        raise self.retry(exc=exc)