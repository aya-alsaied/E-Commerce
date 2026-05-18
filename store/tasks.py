import logging
from decimal import Decimal
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task
def process_orders_chunk(order_ids, target_date):
    
   #منفصل بالطلبات chunk كل يعالج  worker 
    
    from .models import Order

    total_revenue = Decimal('0')
    total_orders  = 0

    for order_id in order_ids:
        try:
            order = Order.objects.get(id=order_id, status='completed')
            total_revenue += order.total_price
            total_orders  += 1
        except Order.DoesNotExist:
            pass

    logger.info(f"[BATCH] Chunk done: {total_orders} orders, revenue: {total_revenue}")
    return {
        "total_orders":  total_orders,
        "total_revenue": str(total_revenue),
        "date":          target_date
    }


@shared_task
def aggregate_batch_results(results, target_date):
  
    #Workers يجمع النتائج في تقرير واحد بعد انتهاء كل 
   
    from .models import DailySalesReport

    total_orders  = sum(r['total_orders'] for r in results)
    total_revenue = sum(Decimal(r['total_revenue']) for r in results)

    DailySalesReport.objects.update_or_create(
        date=target_date,
        defaults={
            'total_orders':  total_orders,
            'total_revenue': total_revenue,
        }
    )

    logger.info(f"[BATCH] Final: {total_orders} orders, revenue: {total_revenue}")
    return {
        "total_orders":  total_orders,
        "total_revenue": str(total_revenue),
        "date":          target_date
    }


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_invoice_async(self, order_id: int):
    import time
    try:
        logger.info(f"[CELERY] Generating invoice for order #{order_id}")
        time.sleep(2)
        logger.info(f"[CELERY] Invoice sent for order #{order_id}")
        return {"status": "success", "order_id": order_id}
    except Exception as exc:
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3)
def send_notification_async(self, order_id: int, user_email: str):
    import time
    try:
        logger.info(f"[CELERY] Sending notification for order #{order_id}")
        time.sleep(1)
        logger.info(f"[CELERY] Notification sent to {user_email}")
        return {"status": "success", "order_id": order_id}
    except Exception as exc:
        raise self.retry(exc=exc)