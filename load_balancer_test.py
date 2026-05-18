import urllib.request
import urllib.error
import json


BASE_URL = 'http://localhost:8090'

def get_token():
    data = json.dumps({
        "username": "testuser",
        "password": "test123"
    }).encode()
    req = urllib.request.Request(
        f'{BASE_URL}/api/login/',
        data=data,
        headers={'Content-Type': 'application/json'},
        method='POST'
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())['access']

token = get_token()
servers = {}

print("Sending 9 requests through Nginx Load Balancer...")
print("=" * 50)

for i in range(9):
    data = json.dumps({
        "product_id": 1,
        "quantity": 1
    }).encode()
    req = urllib.request.Request(
        f'{BASE_URL}/api/orders/',
        data=data,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {token}'
        },
        method='POST'
    )
    try:
        with urllib.request.urlopen(req) as r:
            served_by = r.headers.get('X-Served-By', 'unknown')
            servers[served_by] = servers.get(served_by, 0) + 1
            print(f"Request {i+1:2d} - {served_by}")
    except Exception as e:
        print(f"Request {i+1:2d} - Error: {e}")

print("=" * 50)
print("Distribution:")
for server, count in servers.items():
    percent = count / 9 * 100
    print(f"  {server}: {count} requests ({percent:.1f}%)")