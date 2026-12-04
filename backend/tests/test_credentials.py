from tests.conftest import login, make_user_sync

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
        json={"name": "private", "api_key": MODEL_SECRET},
    ).json()["credential_id"]
    client.cookies.clear()

    assert login(client, "other-b", PASSWORD_B).status_code == 200
    listed = client.get("/api/credentials")
    assert listed.status_code == 200
    assert listed.json()["credentials"] == []
    checks = [
        client.get(f"/api/credentials/{credential_id}/secret"),
        client.patch(f"/api/credentials/{credential_id}", json={"name": "stolen"}),
        client.delete(f"/api/credentials/{credential_id}"),
    ]
    assert all(response.status_code == 404 for response in checks)
    client.cookies.clear()

    assert login(client, "owner-a", PASSWORD_A).status_code == 200
    assert client.get(f"/api/credentials/{credential_id}/secret").json()["api_key"] == MODEL_SECRET
    rows = client.get("/api/credentials").json()["credentials"]
    assert rows[0]["data"]["name"] == "private"
