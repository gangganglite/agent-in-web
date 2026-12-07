from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from agentscope.credential import CredentialFactory, OpenAICredential
from fastapi.testclient import TestClient

from app.core.catalog_model import CatalogCredential
from main import build_app
from tests.conftest import list_users, login, make_user_sync

PASSWORD_A = "password-a"
PASSWORD_B = "password-b"
MODEL_SECRET = "AIW-TEST-MODEL-SECRET-123"


def test_credential_masking_patch_secret_delete_and_auth(app_ctx) -> None:
    make_user_sync(app_ctx, "owner", PASSWORD_A)
    client = app_ctx.client
    unauthenticated = client.get("/api/credentials")
    assert unauthenticated.status_code == 401
    assert login(client, "owner", PASSWORD_A).status_code == 200

    created = client.post(
        "/api/credentials",
        json={"name": "main", "base_url": "http://127.0.0.1:1/v1", "api_key": MODEL_SECRET},
    )
    assert created.status_code == 201
    credential_id = created.json()["credential_id"]

    listed = client.get("/api/credentials")
    assert listed.status_code == 200
    assert MODEL_SECRET not in listed.text
    row = listed.json()["credentials"][0]
    assert row["data"]["api_key"] == "••••••••"
    assert row["data"]["type"] == "openai_credential"
    assert row["data"]["models"] == []

    secret = client.get(f"/api/credentials/{credential_id}/secret")
    assert secret.status_code == 200
    assert secret.json()["api_key"] == MODEL_SECRET

    patched = client.patch(f"/api/credentials/{credential_id}", json={"name": "renamed"})
    assert patched.status_code == 200
    assert patched.json()["data"]["api_key"] == "••••••••"
    assert patched.json()["data"]["base_url"] == "http://127.0.0.1:1/v1"
    assert client.get(f"/api/credentials/{credential_id}/secret").json()["api_key"] == MODEL_SECRET

    for value in ("", "••••••••"):
        response = client.patch(
            f"/api/credentials/{credential_id}",
            json={"api_key": value, "base_url": "http://127.0.0.1:2/v1"},
        )
        assert response.status_code == 200
        assert (
            client.get(f"/api/credentials/{credential_id}/secret").json()["api_key"] == MODEL_SECRET
        )

    replaced = client.patch(f"/api/credentials/{credential_id}", json={"api_key": "NEW-FAKE-KEY"})
    assert replaced.status_code == 200
    assert (
        client.get(f"/api/credentials/{credential_id}/secret").json()["api_key"] == "NEW-FAKE-KEY"
    )

    deleted = client.delete(f"/api/credentials/{credential_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/credentials/{credential_id}/secret").status_code == 404


def test_credentials_are_isolated_between_accounts(app_ctx) -> None:
    make_user_sync(app_ctx, "owner-a", PASSWORD_A)
    make_user_sync(app_ctx, "other-b", PASSWORD_B)
    client = app_ctx.client
    assert login(client, "owner-a", PASSWORD_A).status_code == 200
    credential_id = client.post(
        "/api/credentials",
        json={"name": "private", "api_key": MODEL_SECRET, "models": [{"id": "private-model"}]},
    ).json()["credential_id"]
    client.cookies.clear()

    assert login(client, "other-b", PASSWORD_B).status_code == 200
    listed = client.get("/api/credentials")
    assert listed.status_code == 200
    assert listed.json()["credentials"] == []
    checks = [
        client.get(f"/api/credentials/{credential_id}/secret"),
        client.patch(
            f"/api/credentials/{credential_id}",
            json={"models": [], "expected_updated_at": "another-user"},
        ),
        client.delete(f"/api/credentials/{credential_id}"),
    ]
    assert all(response.status_code == 404 for response in checks)
    client.cookies.clear()

    assert login(client, "owner-a", PASSWORD_A).status_code == 200
    assert client.get(f"/api/credentials/{credential_id}/secret").json()["api_key"] == MODEL_SECRET
    rows = client.get("/api/credentials").json()["credentials"]
    assert rows[0]["data"]["name"] == "private"


@pytest.fixture
def owner_client(app_ctx):
    make_user_sync(app_ctx, "owner", PASSWORD_A)
    assert login(app_ctx.client, "owner", PASSWORD_A).status_code == 200
    return app_ctx.client


def test_catalog_round_trip_and_restart(app_ctx, owner_client) -> None:
    model = {
        "id": "research",
        "label": "研究模型",
        "context_size": 1000000,
        "output_size": 128000,
        "image_input": True,
        "reasoning_levels": [
            {"key": "off", "api_value": "none"},
            {"key": "high", "api_value": "deep"},
        ],
    }
    models = [dict(model, id=" research "), {"id": "Research"}]
    payload = {"name": "gateway", "api_key": MODEL_SECRET, "base_url": "  ", "models": models}
    credential_id = owner_client.post("/api/credentials", json=payload).json()["credential_id"]
    second = owner_client.post("/api/credentials", json={**payload, "name": "another gateway"})
    assert second.status_code == 201

    with TestClient(build_app(app_ctx.settings)) as restarted:
        assert login(restarted, "owner", PASSWORD_A).status_code == 200
        listed = restarted.get("/api/credentials")
        assert MODEL_SECRET not in listed.text
        rows = {row["id"]: row for row in listed.json()["credentials"]}
        data = rows[credential_id]["data"]
        assert data["type"] == "openai_credential"
        assert data["base_url"] is None
        assert data["models"] == [
            model,
            {
                "id": "Research",
                "label": None,
                "context_size": None,
                "output_size": None,
                "image_input": False,
                "reasoning_levels": None,
            },
        ]
        assert rows[second.json()["credential_id"]]["data"]["models"] == data["models"]
        user_id = list_users(app_ctx)[0].id
        record = restarted.portal.call(
            restarted.app.state.core_app.state.storage.get_credential, user_id, credential_id
        )
        restored = CredentialFactory.from_dict(record.data)
        assert isinstance(restored, CatalogCredential)
        assert restored.models[0].model_dump() == model


def test_patch_catalog_preserves_omitted_fields_and_rejects_stale_edits(owner_client) -> None:
    client = owner_client
    credential_id = client.post(
        "/api/credentials",
        json={"name": "first", "api_key": MODEL_SECRET, "models": [{"id": "first"}]},
    ).json()["credential_id"]
    url = f"/api/credentials/{credential_id}"
    first = client.get("/api/credentials").json()["credentials"][0]
    renamed = client.patch(
        url, json={"name": "second", "base_url": "  https://example.invalid/v1  "}
    )
    assert renamed.status_code == 200
    assert renamed.json()["data"]["models"] == first["data"]["models"]
    assert renamed.json()["data"]["base_url"] == "https://example.invalid/v1"
    assert client.patch(url, json={"models": []}).status_code == 422
    assert (
        client.patch(
            url, json={"models": None, "expected_updated_at": renamed.json()["updated_at"]}
        ).status_code
        == 422
    )
    stale = client.patch(
        url,
        json={
            "expected_updated_at": first["updated_at"],
            "models": [],
            "name": "stale",
            "api_key": "FAKE-UNSAVED-KEY",
        },
    )
    assert stale.status_code == 409
    assert client.get("/api/credentials").json()["credentials"] == [renamed.json()]
    assert client.get(f"{url}/secret").json()["api_key"] == MODEL_SECRET
    cleared = client.patch(
        url, json={"models": [], "expected_updated_at": renamed.json()["updated_at"]}
    )
    assert cleared.status_code == 200
    assert cleared.json()["data"]["models"] == []


@pytest.mark.parametrize(
    ("models", "loc"),
    [
        (None, []),
        ([{"id": "  "}], [0, "id"]),
        ([{"id": "A"}, {"id": " A "}], [1, "id"]),
        ([{"id": "a", "context_size": 0}], [0, "context_size"]),
        ([{"id": "a", "output_size": 1.5}], [0, "output_size"]),
        ([{"id": "a", "output_size": 2**53}], [0, "output_size"]),
        ([{"id": "a", "output_size": 23, "context_size": 22}], [0, "output_size"]),
        ([{"id": "a", "reasoning_levels": []}], [0, "reasoning_levels"]),
        (
            [{"id": "a", "reasoning_levels": [{"key": "off", "api_value": "low"}]}],
            [0, "reasoning_levels", 0, "api_value"],
        ),
        (
            [{"id": "a", "reasoning_levels": [{"key": "low", "api_value": " "}]}],
            [0, "reasoning_levels", 0, "api_value"],
        ),
        (
            [
                {
                    "id": "a",
                    "reasoning_levels": [
                        {"key": "low", "api_value": "a"},
                        {"key": "low", "api_value": "b"},
                    ],
                }
            ],
            [0, "reasoning_levels", 1, "key"],
        ),
        (
            [
                {
                    "id": "a",
                    "reasoning_levels": [
                        {"key": "low", "api_value": "a"},
                        {"key": "high", "api_value": "a"},
                    ],
                }
            ],
            [0, "reasoning_levels", 1, "api_value"],
        ),
    ],
)
def test_invalid_catalog_is_atomic_and_locates_field(owner_client, models, loc) -> None:
    response = owner_client.post(
        "/api/credentials",
        json={"name": "bad", "api_key": MODEL_SECRET, "models": models},
    )
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "models", *loc]
    assert set(error) == {"loc", "msg", "type"}
    assert MODEL_SECRET not in response.text
    assert owner_client.get("/api/credentials").json()["credentials"] == []


def test_invalid_credential_body_does_not_echo_request(owner_client, caplog) -> None:
    # A missing required field normally includes the whole request in the validation error.
    response = owner_client.post("/api/credentials", json={"api_key": MODEL_SECRET})
    assert response.status_code == 422
    assert MODEL_SECRET not in response.text
    assert MODEL_SECRET not in caplog.text


def test_credential_without_catalog_projects_empty_directory(app_ctx, owner_client) -> None:
    user_id = list_users(app_ctx)[0].id
    credential_id = owner_client.portal.call(
        app_ctx.app.state.core_app.state.storage.upsert_credential,
        user_id,
        OpenAICredential(name="gateway", api_key=MODEL_SECRET),
    )
    row = owner_client.get("/api/credentials").json()["credentials"][0]
    assert row["data"]["models"] == []
    updated = owner_client.patch(
        f"/api/credentials/{credential_id}",
        json={
            "models": [{"id": "configured"}],
            "expected_updated_at": row["updated_at"],
        },
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["models"][0]["id"] == "configured"


def test_simultaneous_catalog_edits_and_delete(owner_client) -> None:
    client = owner_client
    credential_id = client.post(
        "/api/credentials",
        json={"name": "gateway", "api_key": MODEL_SECRET},
    ).json()["credential_id"]
    url = f"/api/credentials/{credential_id}"
    version = client.get("/api/credentials").json()["credentials"][0]["updated_at"]
    barrier = Barrier(2)

    def edit(model_id):
        barrier.wait(timeout=5)
        return client.patch(
            url, json={"models": [{"id": model_id}], "expected_updated_at": version}
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, ["one", "two"]))
        assert sorted(result.status_code for result in results) == [200, 409]
        winner = next(result.json() for result in results if result.status_code == 200)
        assert client.get("/api/credentials").json()["credentials"] == [winner]
        version = winner["updated_at"]

        def delete():
            barrier.wait(timeout=5)
            return client.delete(url)

        deletion = pool.submit(delete)
        update = pool.submit(edit, "three")
        assert deletion.result().status_code == 204
        assert update.result().status_code in (200, 404)
    assert client.get("/api/credentials").json()["credentials"] == []
