from pathlib import Path

import alembic.config
import httpx
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import hash_password
from app.core.config import settings
from app.database import get_db, get_engine, get_session_factory
from app.main import app
from app.models import Application, AppConfig, Base, User, UserAppAssignment
from app.routes import ai as ai_routes

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


@pytest.fixture(autouse=True)
def reset_database():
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


def test_create_application_initializes_database_config():
    token = login()
    response = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "inventory", "name": "Inventory"},
    )

    assert response.status_code == 201
    with TestingSessionLocal() as db:
        application = db.scalar(
            select(Application).where(Application.app_id == "inventory")
        )
        config = db.scalar(
            select(AppConfig).where(AppConfig.application_id == application.id)
        )
        assert config.config == {}
        assert config.version == 1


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


def test_application_config_reads_and_writes_database():
    token = login()
    get_response = client.get("/applications/default/config", headers=auth(token))
    put_response = client.put(
        "/applications/default/config",
        headers=auth(token),
        json={"config": {"theme": "dark", "pageSize": 25}},
    )

    assert get_response.status_code == 200
    assert get_response.json()["config"] == {"theme": "light"}
    assert get_response.json()["version"] == 1
    assert put_response.status_code == 200
    assert put_response.json()["config"] == {"theme": "dark", "pageSize": 25}
    assert put_response.json()["version"] == 2

    persisted_response = client.get("/applications/default/config", headers=auth(token))
    assert persisted_response.status_code == 200
    assert persisted_response.json()["config"] == {"theme": "dark", "pageSize": 25}
    assert persisted_response.json()["version"] == 2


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
    assert client.post(
        "/ai/grid-configurator/chat",
        json={
            "message": "Enable pagination",
            "current_config": {"dataSource": "people", "columnDefs": []},
        },
    ).status_code == 401


def test_ai_grid_chat_validates_and_preserves_configuration(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")

    async def mock_gemini_response(_request):
        return (
            '{"message":"Pagination enabled.","updated_config":{'
            '"dataSource":"people","columnDefs":[{"field":"name","headerName":"Customer"}],'
            '"options":{"pagination":true}},"changes":["Enabled pagination"]}'
        )

    monkeypatch.setattr(ai_routes, "_request_gemini", mock_gemini_response)
    response = client.post(
        "/ai/grid-configurator/chat",
        headers=auth(login()),
        json={
            "message": "Enable pagination",
            "current_config": {
                "dataSource": "people",
                "columnDefs": [
                    {"field": "name", "headerName": "Name", "cellClass": "customer-cell"},
                ],
                "options": {
                    "pagination": False,
                    "defaultColDef": {"sortable": False},
                },
                "customSetting": {"keep": True},
            },
            "conversation_history": [],
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["updated_config"]["options"]["pagination"] is True
    assert result["updated_config"]["options"]["defaultColDef"] == {"sortable": False}
    assert result["updated_config"]["columnDefs"][0]["cellClass"] == "customer-cell"
    assert result["updated_config"]["customSetting"] == {"keep": True}
    assert result["changes"] == ["Enabled pagination"]


def test_ai_grid_config_merge_supports_arbitrary_options_and_column_removal():
    current = {
        "dataSource": "employees",
        "columnDefs": [
            {"field": "employeeId", "headerName": "Employee ID", "minWidth": 125},
            {"field": "department", "rowGroup": True, "hide": True},
            {"field": "salary", "filter": "agNumberColumnFilter"},
        ],
        "options": {
            "animateRows": True,
            "pagination": True,
            "rowSelection": {"mode": "multiRow", "enableClickSelection": True},
            "customGridOption": {"preserve": True},
        },
    }
    generated = {
        "dataSource": "employees",
        "columnDefs": [
            {"field": "employeeId", "headerName": "ID", "minWidth": 125},
            {"field": "salary", "filter": "agNumberColumnFilter", "floatingFilter": True},
        ],
        "options": {
            "pagination": False,
            "rowSelection": {"mode": "singleRow"},
        },
    }

    merged = ai_routes._merge_grid_configuration(current, generated)

    assert [column["field"] for column in merged["columnDefs"]] == ["employeeId", "salary"]
    assert merged["columnDefs"][0]["headerName"] == "ID"
    assert merged["columnDefs"][1]["floatingFilter"] is True
    assert merged["options"]["pagination"] is False
    assert merged["options"]["animateRows"] is True
    assert merged["options"]["rowSelection"] == {
        "mode": "singleRow",
        "enableClickSelection": True,
    }
    assert merged["options"]["customGridOption"] == {"preserve": True}


def test_ai_grid_config_merge_does_not_copy_properties_to_new_column():
    current = {
        "dataSource": "employees",
        "columnDefs": [
            {"field": "employeeId", "editable": False, "minWidth": 125},
            {"field": "name", "editable": True, "minWidth": 150},
        ],
        "options": {},
    }
    generated = {
        "columnDefs": [
            {"field": "employeeId", "editable": False, "minWidth": 125},
            {"field": "age", "headerName": "Age"},
            {"field": "name", "editable": True, "minWidth": 150},
        ],
    }

    merged = ai_routes._merge_grid_configuration(current, generated)

    assert merged["columnDefs"][1] == {"field": "age", "headerName": "Age"}


def test_ai_grid_chat_accepts_partial_generated_update(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")

    async def mock_gemini_response(_request):
        return (
            '{"message":"Pagination enabled.","updated_config":'
            '{"options":{"pagination":true}},"changes":["Enabled pagination"]}'
        )

    monkeypatch.setattr(ai_routes, "_request_gemini", mock_gemini_response)
    response = client.post(
        "/ai/grid-configurator/chat",
        headers=auth(login()),
        json={
            "message": "Enable pagination",
            "current_config": {
                "dataSource": "employees",
                "columnDefs": [{"field": "employeeId", "editable": False}],
                "options": {
                    "pagination": False,
                    "defaultColDef": {"sortable": True},
                },
            },
        },
    )

    assert response.status_code == 200
    updated = response.json()["updated_config"]
    assert updated["dataSource"] == "employees"
    assert updated["columnDefs"] == [{"field": "employeeId", "editable": False}]
    assert updated["options"] == {
        "pagination": True,
        "defaultColDef": {"sortable": True},
    }


def test_ai_grid_chat_applies_nested_options_without_changing_columns(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")

    async def mock_gemini_response(_request):
        return (
            '{"message":"Updated grid behavior.","updated_config":{'
            '"dataSource":"employees","columnDefs":[{"field":"employeeId","headerName":"Employee ID"}],'
            '"options":{"pagination":true,"paginationPageSize":25,'
            '"defaultColDef":{"sortable":true,"filter":true},'
            '"rowSelection":{"mode":"singleRow"}}},'
            '"changes":["Enabled pagination","Set page size to 25",'
            '"Enabled sorting and filtering","Set single-row selection"]}'
        )

    monkeypatch.setattr(ai_routes, "_request_gemini", mock_gemini_response)
    response = client.post(
        "/ai/grid-configurator/chat",
        headers=auth(login()),
        json={
            "message": "Enable pagination with 25 rows per page, sorting/filtering, and single row selection",
            "current_config": {
                "dataSource": "employees",
                "columnDefs": [{"field": "employeeId", "headerName": "Employee ID"}],
                "options": {
                    "pagination": False,
                    "paginationPageSize": 10,
                    "defaultColDef": {"sortable": False, "filter": False},
                    "rowSelection": {"mode": "multiRow"},
                },
            },
        },
    )

    assert response.status_code == 200
    updated = response.json()["updated_config"]
    assert updated["columnDefs"] == [{"field": "employeeId", "headerName": "Employee ID"}]
    assert updated["options"]["pagination"] is True
    assert updated["options"]["paginationPageSize"] == 25
    assert updated["options"]["defaultColDef"] == {"sortable": True, "filter": True}
    assert updated["options"]["rowSelection"] == {"mode": "singleRow"}


def test_ai_grid_chat_rejects_invalid_generated_configuration(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")

    async def mock_gemini_response(_request):
        return '{"message":"Invalid","updated_config":{"dataSource":42,"columnDefs":[]},"changes":[]}'

    monkeypatch.setattr(ai_routes, "_request_gemini", mock_gemini_response)
    response = client.post(
        "/ai/grid-configurator/chat",
        headers=auth(login()),
        json={
            "message": "Enable pagination",
            "current_config": {"dataSource": "people", "columnDefs": []},
        },
    )

    assert response.status_code == 502
    assert response.json()["detail"] == "Gemini returned a response with an invalid grid configuration."


def test_ai_grid_chat_requires_gemini_key(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    response = client.post(
        "/ai/grid-configurator/chat",
        headers=auth(login()),
        json={
            "message": "Enable pagination",
            "current_config": {"dataSource": "people", "columnDefs": []},
        },
    )

    assert response.status_code == 503


def test_ai_grid_chat_identifies_unavailable_gemini_model(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(settings, "gemini_model", "unavailable-model")

    async def mock_gemini_response(_request):
        request = httpx.Request("POST", "https://example.test")
        response = httpx.Response(404, request=request)
        raise httpx.HTTPStatusError("Not found", request=request, response=response)

    monkeypatch.setattr(ai_routes, "_request_gemini", mock_gemini_response)
    response = client.post(
        "/ai/grid-configurator/chat",
        headers=auth(login()),
        json={
            "message": "Enable pagination",
            "current_config": {"dataSource": "people", "columnDefs": []},
        },
    )

    assert response.status_code == 502
    assert "unavailable-model" in response.json()["detail"]
    assert "HTTP 404" in response.json()["detail"]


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
