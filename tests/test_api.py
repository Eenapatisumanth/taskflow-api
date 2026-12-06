from app.ratelimit import TokenBucketLimiter

from .conftest import register_and_login


def make_project(client, headers, name="Launch"):
    return client.post("/projects", json={"name": name}, headers=headers).json()["id"]


def test_register_login_me(client):
    r = client.post("/auth/register", json={"email": "Bob@Example.com", "name": "Bob", "password": "longpassword"})
    assert r.status_code == 201 and r.json()["email"] == "bob@example.com"
    assert "password" not in r.text
    assert client.post("/auth/register", json={"email": "bob@example.com", "name": "B",
                                                "password": "longpassword"}).status_code == 409
    bad = client.post("/auth/login", data={"username": "bob@example.com", "password": "wrong"})
    assert bad.status_code == 401
    token = client.post("/auth/login", data={"username": "bob@example.com", "password": "longpassword"})
    headers = {"Authorization": f"Bearer {token.json()['access_token']}"}
    assert client.get("/auth/me", headers=headers).json()["name"] == "Bob"


def test_rejects_weak_password_and_bad_token(client):
    r = client.post("/auth/register", json={"email": "x@example.com", "name": "X", "password": "short"})
    assert r.status_code == 422
    assert client.get("/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert client.get("/projects").status_code == 401


def test_task_crud_and_filters(client):
    h = register_and_login(client)
    pid = make_project(client, h)
    for title, prio in [("Write spec", "high"), ("Design UI", "medium"), ("Fix login bug", "high")]:
        assert client.post(f"/projects/{pid}/tasks", json={"title": title, "priority": prio},
                           headers=h).status_code == 201

    page = client.get(f"/projects/{pid}/tasks?priority=high", headers=h).json()
    assert page["total"] == 2

    tid = page["items"][0]["id"]
    r = client.patch(f"/projects/{pid}/tasks/{tid}", json={"status": "done"}, headers=h)
    assert r.json()["status"] == "done"
    assert client.get(f"/projects/{pid}/tasks?status=done", headers=h).json()["total"] == 1
    assert client.get(f"/projects/{pid}/tasks?q=login", headers=h).json()["total"] == 1

    assert client.delete(f"/projects/{pid}/tasks/{tid}", headers=h).status_code == 204
    assert client.get(f"/projects/{pid}/tasks/{tid}", headers=h).status_code == 404


def test_pagination(client):
    h = register_and_login(client)
    pid = make_project(client, h)
    for i in range(25):
        client.post(f"/projects/{pid}/tasks", json={"title": f"task {i}"}, headers=h)
    first = client.get(f"/projects/{pid}/tasks?limit=10&offset=0&sort=created_at", headers=h).json()
    last = client.get(f"/projects/{pid}/tasks?limit=10&offset=20&sort=created_at", headers=h).json()
    assert first["total"] == 25 and len(first["items"]) == 10 and len(last["items"]) == 5
    assert client.get(f"/projects/{pid}/tasks?limit=1000", headers=h).status_code == 422


def test_authorization_between_users(client):
    alice = register_and_login(client, "alice@example.com", "Alice")
    eve = register_and_login(client, "eve@example.com", "Eve")
    pid = make_project(client, alice)

    # a non-member cannot see that the project exists
    assert client.get(f"/projects/{pid}/tasks", headers=eve).status_code == 404
    assert client.get("/projects", headers=eve).json() == []

    # members can work on tasks but cannot delete the project
    client.post(f"/projects/{pid}/members", json={"email": "eve@example.com"}, headers=alice)
    assert client.post(f"/projects/{pid}/tasks", json={"title": "hi"}, headers=eve).status_code == 201
    assert client.delete(f"/projects/{pid}", headers=eve).status_code == 403
    assert client.post(f"/projects/{pid}/members", json={"email": "alice@example.com"},
                       headers=eve).status_code == 403
    assert client.delete(f"/projects/{pid}", headers=alice).status_code == 204


def test_assignee_must_be_member(client):
    alice = register_and_login(client, "alice@example.com", "Alice")
    register_and_login(client, "bob@example.com", "Bob")
    pid = make_project(client, alice)
    r = client.post(f"/projects/{pid}/tasks", json={"title": "t", "assignee_id": 2}, headers=alice)
    assert r.status_code == 422


def test_token_bucket_refills():
    now = [0.0]
    limiter = TokenBucketLimiter(capacity=3, refill_per_sec=1.0, clock=lambda: now[0])
    assert all(limiter.allow("ip")[0] for _ in range(3))
    allowed, retry = limiter.allow("ip")
    assert not allowed and retry > 0
    now[0] += 1.0
    assert limiter.allow("ip")[0]
    assert limiter.allow("other-ip")[0]  # buckets are per client


def test_login_is_rate_limited(client):
    statuses = [client.post("/auth/login", data={"username": "a@b.co", "password": "x"}).status_code
                for _ in range(15)]
    assert 429 in statuses
