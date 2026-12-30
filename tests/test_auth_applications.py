from pathlib import Path

import alembic.config
import httpx
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import hash_password
from app.core.config import settings
from app.database import get_db, get_engine, get_session_factory
from app.main import app
from app.models import Application, AppConfig, Base, User, UserAppAssignment, UserRole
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
        role="super_admin",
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


def test_admin_user_scope_and_application_assignment_limits():
    super_admin_token = login()
    super_admin_id = client.get("/auth/me", headers=auth(super_admin_token)).json()["id"]
    application = client.post(
        "/applications",
        headers=auth(super_admin_token),
        json={"app_id": "managed-app", "name": "Managed App"},
    ).json()
    other_application = client.post(
        "/applications",
        headers=auth(super_admin_token),
        json={"app_id": "other-app", "name": "Other App"},
    ).json()

    admin = client.post(
        "/users",
        headers=auth(super_admin_token),
        json={
            "name": "Scoped Admin",
            "email": "scoped-admin@example.com",
            "password": "admin-password",
            "role": "ADMIN",
        },
    )
    assert admin.status_code == 201
    assert admin.json()["role"] == "admin"
    assert admin.json()["created_by"] == super_admin_id
    admin_id = admin.json()["id"]
    admin_token = login("scoped-admin@example.com", "admin-password")

    user_response = client.post(
        "/users",
        headers=auth(admin_token),
        json={
            "name": "Managed User",
            "email": "scoped-user@example.com",
            "password": "user-password",
            "application_ids": [application["id"]],
        },
    )
    assert user_response.status_code == 403

    assigned = client.put(
        f"/users/{admin_id}",
        headers=auth(super_admin_token),
        json={"application_ids": [application["id"]]},
    )
    assert assigned.status_code == 200

    user_response = client.post(
        "/users",
        headers=auth(admin_token),
        json={
            "name": "Managed User",
            "email": "scoped-user@example.com",
            "password": "user-password",
            "application_ids": [],
            "default_application_id": application["id"],
        },
    )
    assert user_response.status_code == 201
    assert user_response.json()["created_by"] == admin_id
    assert user_response.json()["default_application_id"] == application["id"]
    assert client.get(
        "/applications/managed-app",
        headers=auth(login("scoped-user@example.com", "user-password")),
    ).status_code == 200
    assigned_to_user = client.get(
        f"/users/{user_response.json()['id']}/applications",
        headers=auth(super_admin_token),
    )
    assert [item["app_id"] for item in assigned_to_user.json()] == ["managed-app"]
    with TestingSessionLocal() as db:
        managed_user = db.get(User, user_response.json()["id"])
        assert managed_user.applications == []
    user_token = login("scoped-user@example.com", "user-password")
    assert client.get("/users", headers=auth(user_token)).status_code == 403
    assert client.post(
        "/users",
        headers=auth(user_token),
        json={
            "name": "Unauthorized User",
            "email": "unauthorized-user@example.com",
            "password": "user-password",
        },
    ).status_code == 403

    second_admin = client.post(
        "/users",
        headers=auth(super_admin_token),
        json={
            "name": "Other Admin",
            "email": "other-admin@example.com",
            "password": "admin-password",
            "role": "admin",
        },
    )
    assert second_admin.status_code == 201
    assert [item["email"] for item in client.get("/users", headers=auth(admin_token)).json()] == [
        "scoped-user@example.com"
    ]
    assert client.get(
        f"/users/{second_admin.json()['id']}",
        headers=auth(admin_token),
    ).status_code == 404
    assert client.put(
        f"/users/{second_admin.json()['id']}",
        headers=auth(admin_token),
        json={"role": "user"},
    ).status_code == 404
    assert client.put(
        f"/users/{admin_id}",
        headers=auth(admin_token),
        json={"role": "user"},
    ).status_code == 404
    assert client.put(
        f"/users/{user_response.json()['id']}",
        headers=auth(admin_token),
        json={"role": "admin"},
    ).status_code == 403

    assert client.post(
        "/users",
        headers=auth(admin_token),
        json={
            "name": "Forbidden Admin",
            "email": "forbidden-admin@example.com",
            "password": "admin-password",
            "role": "admin",
        },
    ).status_code == 403
    assert client.post(
        "/applications",
        headers=auth(admin_token),
        json={"app_id": "admin-created-app", "name": "Not Allowed"},
    ).status_code == 403
    assert client.put(
        f"/users/{user_response.json()['id']}",
        headers=auth(admin_token),
        json={"application_ids": [other_application["id"]]},
    ).status_code == 403
    assert client.get("/applications/managed-app", headers=auth(admin_token)).status_code == 200
    assert client.get("/applications/other-app", headers=auth(admin_token)).status_code == 403


def test_super_admin_is_not_managed_and_has_automatic_application_access():
    token = login()
    inactive_application = client.post(
        "/applications",
        headers=auth(token),
        json={"app_id": "inactive-app", "name": "Inactive App", "is_active": False},
    )
    assert inactive_application.status_code == 201
    assert client.get("/applications/inactive-app", headers=auth(token)).status_code == 200
    assert "inactive-app" in {
        item["app_id"] for item in client.get("/applications", headers=auth(token)).json()
    }

    current_user = client.get("/auth/me", headers=auth(token)).json()
    assert client.put(
        f"/users/{current_user['id']}",
        headers=auth(token),
        json={"is_active": False},
    ).status_code == 404
    assert client.delete(
        f"/users/{current_user['id']}",
        headers=auth(token),
    ).status_code == 404
    assert client.post(
        "/users",
        headers=auth(token),
        json={
            "name": "Second Super Admin",
            "email": "second-super@example.com",
            "password": "password123",
            "role": "SUPER_ADMIN",
        },
    ).status_code == 422

    with TestingSessionLocal() as db:
        super_admin = db.scalar(select(User).where(User.email == "admin@example.com"))
        assert super_admin.applications == []
        db.add(
            User(
                name="Another Super Admin",
                email="another-super@example.com",
                password_hash=hash_password("password123"),
                role="super_admin",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()


def test_user_model_supports_roles_creator_and_audit_fields():
    with TestingSessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == "admin@example.com"))
        user = User(
            name="Managed User",
            email="managed@example.com",
            hashed_password=hash_password("user-password"),
            role="USER",
            created_by=admin.id,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        assert user.role == UserRole.USER.value
        assert user.password_hash == user.hashed_password
        assert user.creator.id == admin.id
        assert user.created_at is not None
        assert user.updated_at is not None

    with pytest.raises(ValueError, match="Role must be"):
        User(role="manager")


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
    command.upgrade(config, "20261226_0003")

    migration_engine = get_engine()
    with migration_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (name, email, password_hash, role, is_active) "
                "VALUES ('Existing Admin', 'existing@example.com', 'hash', 'admin', 1)"
            )
        )
        existing_user_id = connection.execute(
            text("SELECT id FROM users WHERE email = 'existing@example.com'")
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO applications (app_id, name, is_active, is_default) "
                "VALUES ('existing-app', 'Existing App', 1, 0)"
            )
        )
        existing_application_id = connection.execute(
            text("SELECT id FROM applications WHERE app_id = 'existing-app'")
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO user_app_assignments (user_id, application_id) "
                "VALUES (:user_id, :application_id)"
            ),
            {"user_id": existing_user_id, "application_id": existing_application_id},
        )
    command.upgrade(config, "head")

    inspector = inspect(migration_engine)
    assert {"users", "applications", "user_app_assignments", "app_configs"}.issubset(set(inspector.get_table_names()))
    assert "launch_url" in {column["name"] for column in inspector.get_columns("applications")}
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    assert {"default_application_id", "created_by", "created_at", "updated_at"}.issubset(user_columns)
    assert any(item["name"] == "fk_users_created_by_users" for item in inspector.get_foreign_keys("users"))
    assert any(item["name"] == "ck_users_role" for item in inspector.get_check_constraints("users"))
    assert any(item["name"] == "uq_users_single_super_admin" for item in inspector.get_indexes("users"))
    with migration_engine.connect() as connection:
        existing_user = connection.execute(
            text(
                "SELECT role, created_by, created_at, updated_at FROM users "
                "WHERE email = 'existing@example.com'"
            )
        ).one()
    assert existing_user.role == "admin"
    assert existing_user.created_by is None
    assert existing_user.created_at is not None
    assert existing_user.updated_at is not None
    with migration_engine.connect() as connection:
        assert connection.execute(
            text(
                "SELECT 1 FROM user_app_assignments "
                "WHERE user_id = :user_id AND application_id = :application_id"
            ),
            {"user_id": existing_user_id, "application_id": existing_application_id},
        ).scalar_one() == 1

    command.downgrade(config, "base")
    inspector = inspect(migration_engine)
    assert "alembic_version" in inspector.get_table_names()
    assert set(inspector.get_table_names()) == {"alembic_version"}

    get_engine.cache_clear()
    get_session_factory.cache_clear()
    settings.database_url = None
