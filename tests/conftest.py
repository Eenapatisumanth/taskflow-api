import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import database
from app.database import Base, get_db
from app.main import app


@pytest.fixture
def client():
    from sqlalchemy import create_engine

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    app.middleware_stack = None  # rebuild middleware so each test gets fresh rate-limit buckets
    original = database.SessionLocal
    database.SessionLocal = TestSession
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    database.SessionLocal = original


def register_and_login(client, email="ada@example.com", name="Ada") -> dict:
    client.post("/auth/register", json={"email": email, "name": name, "password": "s3cure-pass"})
    r = client.post("/auth/login", data={"username": email, "password": "s3cure-pass"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
