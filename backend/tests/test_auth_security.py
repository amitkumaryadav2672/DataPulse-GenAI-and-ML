from tests.conftest import register_and_login


def test_health_endpoint(client):
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert root_resp.json()["status"] == "ok"

    api_root_resp = client.get("/api/v1")
    assert api_root_resp.status_code == 200
    assert api_root_resp.json()["status"] == "ok"

    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_signup_login_me_and_logout_flow(client):
    signup_resp = client.post(
        "/api/v1/auth/signup",
        json={
            "email": "user@datapulse.ai",
            "full_name": "Data User",
            "password": "StrongPass1",
        },
    )
    assert signup_resp.status_code == 201
    payload = signup_resp.json()
    assert "access_token" in payload
    assert payload["user"]["email"] == "user@datapulse.ai"
    assert "hashed_password" not in payload["user"]

    # Login with valid credentials
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "user@datapulse.ai", "password": "StrongPass1"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Me endpoint
    me_resp = client.get("/api/v1/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "user@datapulse.ai"

    # Logout endpoint revokes active JWT via token_version increment
    logout_resp = client.post("/api/v1/auth/logout", headers=headers)
    assert logout_resp.status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401

    # Security headers present on API responses
    assert logout_resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert logout_resp.headers.get("X-Frame-Options") == "DENY"
    assert "frame-ancestors 'none'" in (
        logout_resp.headers.get("Content-Security-Policy") or ""
    )
    assert logout_resp.headers.get("X-Request-ID")


def test_log_redacting_filter_masks_secrets():
    import logging
    from app.core.logging import RedactingFilter

    record = logging.LogRecord(
        name="datapulse",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Auth header Bearer eyJhbGciOiJIUzI1NiJ9 and key AIzaSyDummyKey123456789012345 and AQ.Ab8DummyKey123456789012345",
        args=(),
        exc_info=None,
    )
    assert RedactingFilter().filter(record) is True
    assert "eyJhbGciOiJIUzI1NiJ9" not in record.msg
    assert "AIzaSyDummyKey" not in record.msg
    assert "AQ.Ab8DummyKey" not in record.msg
    assert "[REDACTED]" in record.msg


def test_rate_limiter_prunes_stale_keys():
    from app.core.rate_limit import InMemoryRateLimiter

    limiter = InMemoryRateLimiter()
    limiter._hits["stale:1.2.3.4"].append(0.0)
    limiter._checks_since_prune = 255
    limiter.check("active:5.6.7.8", max_requests=5, window_seconds=60)
    assert "stale:1.2.3.4" not in limiter._hits
    assert "active:5.6.7.8" in limiter._hits


def test_database_url_normalization():
    from app.core.config import Settings

    s1 = Settings(DATABASE_URL="postgres://user:pass@host:5432/db")
    assert s1.DATABASE_URL == "postgresql+psycopg://user:pass@host:5432/db"
    s2 = Settings(DATABASE_URL="postgresql://user:pass@host:5432/db")
    assert s2.DATABASE_URL == "postgresql+psycopg://user:pass@host:5432/db"
    s3 = Settings(DATABASE_URL="postgresql+psycopg://user:pass@host:5432/db?sslmode=require")
    assert s3.DATABASE_URL == "postgresql+psycopg://user:pass@host:5432/db?sslmode=require"
    s4 = Settings(DATABASE_URL="postgresql+asyncpg://user:pass@host:5432/db")
    assert s4.DATABASE_URL == "postgresql+asyncpg://user:pass@host:5432/db"


def test_spoofed_forwarded_for_ignored_without_trusted_proxy(client, monkeypatch):
    from app.core.config import get_settings
    from app.core.rate_limit import rate_limiter

    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "2")
    monkeypatch.setenv("TRUSTED_PROXIES", "")
    get_settings.cache_clear()
    rate_limiter.reset()

    # Attacker rotates X-Forwarded-For header on every attempt -> must still be rate-limited!
    for idx in range(2):
        r = client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": f"10.0.0.{idx + 1}"},
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        assert r.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        headers={"X-Forwarded-For": "10.0.0.99"},
        json={"email": "nobody@example.com", "password": "wrong"},
    )
    assert blocked.status_code == 429


def test_login_rate_limiting(client, monkeypatch):
    from app.core.config import get_settings
    from app.core.rate_limit import rate_limiter

    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "3")
    get_settings.cache_clear()
    rate_limiter.reset()

    for _ in range(3):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
    )
    assert blocked.status_code == 429


def test_duplicate_email_and_validation_errors(client):
    register_and_login(client, email="dup@example.com")

    dup_resp = client.post(
        "/api/v1/auth/signup",
        json={
            "email": "dup@example.com",
            "full_name": "Duplicate User",
            "password": "Password123",
        },
    )
    assert dup_resp.status_code == 409

    weak_pw_resp = client.post(
        "/api/v1/auth/signup",
        json={
            "email": "weak@example.com",
            "full_name": "Weak Pw",
            "password": "onlyletters",
        },
    )
    assert weak_pw_resp.status_code == 422


def test_unauthorized_and_invalid_login(client):
    register_and_login(client, email="real@example.com", password="Password123")

    wrong_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "real@example.com", "password": "WrongPassword1"},
    )
    assert wrong_pw.status_code == 401

    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer invalid.jwt.token"},
        ).status_code
        == 401
    )
    assert client.get("/api/v1/datasets").status_code == 401


def test_database_operational_error_preserves_cors_headers():
    from fastapi.testclient import TestClient
    from sqlalchemy.exc import OperationalError
    from app.core.database import get_db
    from app.main import app

    class _FailingSession:
        def query(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("auth failed"))

    def _failing_db():
        yield _FailingSession()

    app.dependency_overrides[get_db] = _failing_db
    try:
        test_client = TestClient(app, raise_server_exceptions=False)
        resp = test_client.post(
            "/api/v1/auth/signup",
            headers={"Origin": "http://localhost:5173"},
            json={
                "email": "cors-check@example.com",
                "full_name": "Cors Check",
                "password": "Password123",
            },
        )
        assert resp.status_code == 503
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert "Database connection unavailable" in resp.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_profile_update_and_password_change_rotates_sessions(client):
    auth = register_and_login(
        client, email="profile_user@example.com", password="Password123"
    )
    old_headers = auth["headers"]

    # Unauthorized profile edit rejected
    assert client.patch("/api/v1/auth/me", json={"full_name": "Anon User"}).status_code == 401

    # Invalid short name rejected
    bad_name = client.patch(
        "/api/v1/auth/me", headers=old_headers, json={"full_name": " A "}
    )
    assert bad_name.status_code == 422

    # Valid profile update
    updated = client.patch(
        "/api/v1/auth/me",
        headers=old_headers,
        json={"full_name": "  Dr. Priya Sharma  "},
    )
    assert updated.status_code == 200
    assert updated.json()["full_name"] == "Dr. Priya Sharma"
    assert updated.json()["email"] == "profile_user@example.com"

    # Wrong current password rejected
    wrong_cp = client.post(
        "/api/v1/auth/change-password",
        headers=old_headers,
        json={"current_password": "WrongPassword1", "new_password": "NewPassword456"},
    )
    assert wrong_cp.status_code == 401

    # Weak new password rejected
    weak_np = client.post(
        "/api/v1/auth/change-password",
        headers=old_headers,
        json={"current_password": "Password123", "new_password": "onlyletters"},
    )
    assert weak_np.status_code == 422

    # Same password rejected
    same_np = client.post(
        "/api/v1/auth/change-password",
        headers=old_headers,
        json={"current_password": "Password123", "new_password": "Password123"},
    )
    assert same_np.status_code == 400

    # Valid password change rotates token_version and invalidates old token
    changed = client.post(
        "/api/v1/auth/change-password",
        headers=old_headers,
        json={"current_password": "Password123", "new_password": "NewPassword456"},
    )
    assert changed.status_code == 200
    new_token = changed.json()["access_token"]
    assert changed.json()["user"]["full_name"] == "Dr. Priya Sharma"

    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {new_token}"}
        ).status_code
        == 200
    )

    # Old password fails on login; new password succeeds
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "profile_user@example.com", "password": "Password123"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "profile_user@example.com", "password": "NewPassword456"},
        ).status_code
        == 200
    )


def test_account_export_and_deletion_isolation(client):
    from app.services.storage_service import StorageService

    user_a = register_and_login(client, email="export_a@example.com", password="Password123")
    user_b = register_and_login(client, email="export_b@example.com", password="Password123")

    # Upload one dataset per user
    csv_bytes = b"region,units,revenue\nNorth,10,200\nSouth,15,300\n"
    up_a = client.post(
        "/api/v1/datasets/upload",
        headers=user_a["headers"],
        files={"file": ("a_data.csv", csv_bytes, "text/csv")},
    )
    up_b = client.post(
        "/api/v1/datasets/upload",
        headers=user_b["headers"],
        files={"file": ("b_data.csv", csv_bytes, "text/csv")},
    )
    assert up_a.status_code == 201 and up_b.status_code == 201

    # Unauthenticated export blocked
    assert client.get("/api/v1/auth/me/export").status_code == 401

    # User A export defaults to PDF, contains only User A data and no secrets
    exp_pdf = client.get("/api/v1/auth/me/export", headers=user_a["headers"])
    assert exp_pdf.status_code == 200
    assert "application/pdf" in exp_pdf.headers.get("content-type", "")
    assert "datapulse-account-export.pdf" in exp_pdf.headers.get("content-disposition", "")
    assert exp_pdf.content.startswith(b"%PDF-")
    assert b"export_a@example.com" in exp_pdf.content
    assert b"a_data" in exp_pdf.content
    assert b"b_data" not in exp_pdf.content
    assert b"hashed_password" not in exp_pdf.content
    assert b"token_version" not in exp_pdf.content

    # Explicit ?format=json remains sanitized as well
    exp = client.get("/api/v1/auth/me/export?format=json", headers=user_a["headers"])
    assert exp.status_code == 200
    assert "datapulse-account-export.json" in exp.headers.get("content-disposition", "")
    payload = exp.json()
    assert payload["profile"]["email"] == "export_a@example.com"
    assert "hashed_password" not in payload["profile"]
    assert "token_version" not in payload["profile"]
    assert [d["name"] for d in payload["datasets"]] == ["a_data"]

    # Account delete validation: wrong confirmation and wrong password
    bad_confirm = client.request(
        "DELETE",
        "/api/v1/auth/me",
        headers=user_a["headers"],
        json={"current_password": "Password123", "confirmation": "nope"},
    )
    assert bad_confirm.status_code == 422

    bad_pw = client.request(
        "DELETE",
        "/api/v1/auth/me",
        headers=user_a["headers"],
        json={"current_password": "WrongPassword1", "confirmation": "DELETE"},
    )
    assert bad_pw.status_code == 401

    # Valid deletion removes User A & User A files while leaving User B intact
    deleted = client.request(
        "DELETE",
        "/api/v1/auth/me",
        headers=user_a["headers"],
        json={"current_password": "Password123", "confirmation": "DELETE"},
    )
    assert deleted.status_code == 200
    assert client.get("/api/v1/auth/me", headers=user_a["headers"]).status_code == 401

    storage = StorageService()
    user_a_dir = storage.base_dir / user_a["user"]["id"]
    assert not user_a_dir.exists()

    # User B remains authenticated and owns their dataset + files
    b_datasets = client.get("/api/v1/datasets", headers=user_b["headers"])
    assert b_datasets.status_code == 200
    assert [d["name"] for d in b_datasets.json()["items"]] == ["b_data"]
