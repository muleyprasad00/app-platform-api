import json
from pathlib import Path

import alembic.config
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import hash_password
from app.core.config import settings
from app.database import get_db, get_engine, get_session_factory
from app.main import app
from app.models import Application, AppConfig, Base, User, UserAppAssignment
from app.routes import applications as application_routes

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


@pytest.fixture(autouse=True)
def reset_database(monkeypatch):
    monkeypatch.setattr(application_routes, "get_repository", lambda: {"default_branch": "main"})
    monkeypatch.setattr(application_routes, "list_configuration_files", lambda application, branch: [])
    def save_configuration(application, filename, branch, content, message):
        try:
            json.dumps(content, allow_nan=False)
        except (TypeError, ValueError):
            raise application_routes.GitHubServiceError(
                "Content must be valid JSON.", 422
            ) from None
        return {
            "operation": "created",
            "commit_sha": "test-commit",
        }

    monkeypatch.setattr(application_routes, "save_configuration", save_configuration)
    db = TestingSessionLocal()
    db.query(UserAppAssignment).delete()
    db.query(AppConfig).delete()
    db.query(Application).delete()
    db.query(User).delete()

    admin = User(
        name="Admin",
        email="admin@example.com",
        password_hash=hash_password("admin-password"),
        role="admin",
        is_active=True,
    )
    default_app = Application(app_id="default", name="Default", is_active=True, is_default=True)
    db.add_all([admin, default_app])
    db.flush()
    db.add(AppConfig(application_id=default_app.id, config={"theme": "light"}, version=1))
    db.commit()
    db.close()


def override_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_db
settings.jwt_secret = "test-only-secret"
client = TestClient(app)


def login(email="admin@example.com", password="admin-password"):
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_login_and_jwt_me():
    token = login()
    response = client.get("/auth/me", headers=auth(token))
    assert response.status_code == 200
    assert response.json()["email"] == "admin@example.com"

    response = client.get("/auth/me", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401


def test_create_app_assign_user_and_fetch_accessible_apps():
    token = login()
    app_response = client.post(
        "/applications",
        headers=auth(token),
        json={
            "app_id": "sales",
            "name": "Sales",
            "launch_url": "https://sales.example.com",
            "is_active": True,
            "is_default": False,
        },
    )
    assert app_response.status_code == 201
    assert app_response.json()["launch_url"] == "https://sales.example.com"

    user_response = client.post(
        "/users",
        headers=auth(token),
        json={
            "name": "User",
            "email": "user@example.com",
            "password": "password123",
            "role": "user",
            "application_ids": [app_response.json()["id"]],
        },
    )
    assert user_response.status_code == 201

    assigned = client.get(
        f"/users/{user_response.json()['id']}/applications",
        headers=auth(token),
    )
    assert assigned.status_code == 200
    assert [item["app_id"] for item in assigned.json()] == ["sales"]
    assert assigned.json()[0]["launch_url"] == "https://sales.example.com"

    user_token = login("user@example.com", "password123")
    accessible = client.get("/applications", headers=auth(user_token))
    assert accessible.status_code == 200
    assert {item["app_id"] for item in accessible.json()} == {"default", "sales"}


def test_create_application_initializes_config_repo_file(monkeypatch):
    writes = []
    monkeypatch.setattr(
        application_routes,
        "save_configuration",
        lambda application, filename, branch, content, message: writes.append(
            (application, filename, branch, content)
        )
        or {"operation": "created", "commit_sha": "test-commit"},
    )

    token = login()
    response = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "inventory", "name": "Inventory"},
    )

    assert response.status_code == 201
    assert writes == [("inventory", "config.json", "main", {})]


def test_create_application_preserves_existing_config_repo_file(monkeypatch):
    writes = []
    monkeypatch.setattr(
        application_routes,
        "list_configuration_files",
        lambda application, branch: ["config.json"],
    )
    monkeypatch.setattr(
        application_routes,
        "save_configuration",
        lambda *args: writes.append(args),
    )

    token = login()
    response = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "inventory", "name": "Inventory"},
    )

    assert response.status_code == 201
    assert writes == []


def test_user_default_application_must_be_assigned_or_platform_default():
    token = login()
    sales = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "sales", "name": "Sales"},
    ).json()
    user = client.post(
        "/users",
        headers=auth(token),
        json={
            "name": "User",
            "email": "user@example.com",
            "password": "password123",
            "role": "user",
            "application_ids": [sales["id"]],
            "default_application_id": sales["id"],
        },
    )

    assert user.status_code == 201
    assert user.json()["default_application_id"] == sales["id"]

    user_token = login("user@example.com", "password123")
    current_user = client.get("/auth/me", headers=auth(user_token))
    assert current_user.json()["default_application_id"] == sales["id"]
    assert client.get("/applications/sales", headers=auth(user_token)).status_code == 200

    other = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "other", "name": "Other"},
    ).json()
    invalid_update = client.put(
        f"/users/{user.json()['id']}",
        headers=auth(token),
        json={"default_application_id": other["id"]},
    )
    assert invalid_update.status_code == 422


def test_default_app_config_uses_config_json_for_read_and_write(monkeypatch):
    calls = []

    monkeypatch.setattr(
        application_routes,
        "get_repository",
        lambda: {"default_branch": "main"},
    )

    def fake_get_configuration(application, filename, branch):
        calls.append(("get", application, filename, branch))
        return {"content": {"theme": "light"}, "sha": "abc123"}

    def fake_save_configuration(application, filename, branch, config, message):
        calls.append(("save", application, filename, branch))
        return {"operation": "updated", "commit_sha": "def456"}

    monkeypatch.setattr(application_routes, "get_configuration", fake_get_configuration)
    monkeypatch.setattr(application_routes, "save_configuration", fake_save_configuration)

    token = login()
    get_response = client.get("/applications/default/config", headers=auth(token))
    put_response = client.put(
        "/applications/default/config",
        headers=auth(token),
        json={"config": {"theme": "dark", "pageSize": 25}},
    )

    assert get_response.status_code == 200
    assert get_response.json()["config"] == {"theme": "light"}
    assert get_response.json()["sha"] == "abc123"
    assert put_response.status_code == 200
    assert put_response.json()["operation"] == "updated"
    assert put_response.json()["config"] == {"theme": "dark", "pageSize": 25}
    assert put_response.json()["commit_sha"] == "def456"
    assert calls == [
        ("get", "default", "config.json", "main"),
        ("save", "default", "config.json", "main"),
    ]


def test_existing_application_can_become_default():
    token = login()
    created = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "sales", "name": "Sales", "is_active": True},
    )
    assert created.status_code == 201

    response = client.put(
        "/applications/sales",
        headers=auth(token),
        json={"is_default": True},
    )

    assert response.status_code == 200
    assert response.json()["is_default"] is True
    applications = {
        item["app_id"]: item
        for item in client.get("/applications", headers=auth(token)).json()
    }
    assert applications["default"]["is_default"] is False
    assert applications["sales"]["is_default"] is True


def test_application_can_be_created_as_default():
    token = login()

    response = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "sales", "name": "Sales", "is_active": True, "is_default": True},
    )

    assert response.status_code == 201
    assert response.json()["is_default"] is True
    applications = client.get("/applications", headers=auth(token)).json()
    assert [item["app_id"] for item in applications if item["is_default"]] == ["sales"]


def test_application_launch_url_can_be_updated_and_cleared():
    token = login()
    created = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "sales", "name": "Sales"},
    )
    assert created.status_code == 201
    assert created.json()["launch_url"] is None

    response = client.put(
        "/applications/sales",
        headers=auth(token),
        json={"launch_url": "https://sales.example.com"},
    )
    assert response.status_code == 200
    assert response.json()["launch_url"] == "https://sales.example.com"

    response = client.put(
        "/applications/sales",
        headers=auth(token),
        json={"launch_url": None},
    )
    assert response.status_code == 200
    assert response.json()["launch_url"] is None


def test_non_member_cannot_access_or_update_application():
    token = login()
    sales = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "private", "name": "Private", "is_active": True, "is_default": False},
    )
    assert sales.status_code == 201

    user = client.post(
        "/users",
        headers=auth(token),
        json={"name": "Other", "email": "other@example.com", "password": "password123", "role": "user", "application_ids": []},
    )
    assert user.status_code == 201
    user_token = login("other@example.com", "password123")

    assert client.get("/applications/private", headers=auth(user_token)).status_code == 403
    assert client.get("/applications/private/config", headers=auth(user_token)).status_code == 403
    assert client.put("/applications/private/config", headers=auth(user_token), json={"config": {"bad": True}}).status_code == 403


def test_unauthenticated_requests_are_rejected():
    assert client.get("/applications").status_code == 401
    assert client.get("/applications/default/config").status_code == 401
    assert client.put("/applications/default/config", json={"config": {"theme": "dark"}}).status_code == 401


def test_invalid_configuration_json_is_rejected():
    token = login()
    response = client.put(
        "/applications/default/config",
        headers=auth(token),
        json={"config": []},
    )
    assert response.status_code == 422

    response = client.put(
        "/applications/default/config",
        content='{"config":{"value":NaN}}',
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    assert response.status_code == 422


def test_alembic_upgrade_and_downgrade(tmp_path: Path):
    database_path = tmp_path / "migration.db"
    settings.database_url = f"sqlite:///{database_path.as_posix()}"
    get_engine.cache_clear()
    get_session_factory.cache_clear()

    config = alembic.config.Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "head")

    migration_engine = get_engine()
    inspector = inspect(migration_engine)
    assert {"users", "applications", "user_app_assignments", "app_configs"}.issubset(set(inspector.get_table_names()))
    assert "launch_url" in {column["name"] for column in inspector.get_columns("applications")}
    assert "default_application_id" in {column["name"] for column in inspector.get_columns("users")}

    command.downgrade(config, "base")
    inspector = inspect(migration_engine)
    assert "alembic_version" in inspector.get_table_names()
    assert set(inspector.get_table_names()) == {"alembic_version"}

    get_engine.cache_clear()
    get_session_factory.cache_clear()
    settings.database_url = None
