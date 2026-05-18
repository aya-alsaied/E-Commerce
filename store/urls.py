from django.urls import path
from . import views

urlpatterns = [
    path('products/',          views.product_list,             name='product-list'),
    path('orders/',            views.place_order,              name='place-order'),
    path('wallet/',            views.wallet_balance,           name='wallet-balance'),
    path('semaphore/status/',  views.semaphore_status,         name='semaphore-status'),
    path('batch/daily-sales/', views.process_daily_sales_batch, name='batch-daily-sales'),
]