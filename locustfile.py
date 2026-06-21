"""
locustfile.py - Full System Stress Test
يختبر كل المتطلبات معاً عبر Nginx
"""
from locust import HttpUser, task, between


class EcommerceUser(HttpUser):
    wait_time = between(0.5, 1.5)
    token = None

    def on_start(self):
        """تسجيل دخول عبر Nginx"""
        response = self.client.post("/api/login/", json={
            "username": "testuser",
            "password": "test123"
        })
        if response.status_code == 200:
            self.token = response.json()['access']

    @task(5)
    def view_products(self):
        """
        المتطلب 6: Distributed Cache
        أول طلب من DB، الباقي من Redis
        """
        self.client.get("/api/products/")

    @task(2)
    def check_wallet(self):
        """عرض الرصيد"""
        if self.token:
            self.client.get(
                "/api/wallet/",
                headers={"Authorization": f"Bearer {self.token}"}
            )

    @task(3)
    def place_order(self):
        """
        المتطلب 1: Race Condition
        المتطلب 2: Semaphore
        المتطلب 3: Celery Async
        المتطلب 7: Distributed Lock
        المتطلب 8: ACID
        """
        if self.token:
            self.client.post(
                "/api/orders/",
                json={"product_id": 1, "quantity": 1},
                headers={"Authorization": f"Bearer {self.token}"}
            )

    @task(1)
    def daily_batch(self):
        """
        المتطلب 4: Batch Processing
        """
        from datetime import date
        self.client.post(
            "/api/batch/daily-sales/",
            json={"date": str(date.today())}
        )

    @task(1)
    def check_cache_status(self):
        """المتطلب 6: Cache Status"""
        self.client.get("/api/cache/status/")

    @task(1)
    def check_load_balancer(self):
        """المتطلب 5: Load Balancer Status"""
        self.client.get("/api/load-balancer/")