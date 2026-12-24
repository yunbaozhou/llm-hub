from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from llm_hub.database import SessionLocal
from llm_hub.models import ChangeEvent

ADMIN_HEADERS = {"X-Admin-Key": "test-admin-key"}


def test_admin_page_and_api_require_independent_key(client: TestClient) -> None:
    page = client.get("/admin")
    assert page.status_code == 200
    assert "模型版本" in page.text
    assert "厂商管理" in page.text
    assert 'id="provider-filter"' in page.text
    assert 'id="provider-rows"' in page.text
    assert 'class="admin-brand" href="/"' in page.text
    assert 'id="model-pagination"' in page.text
    assert 'id="provider-pagination"' in page.text
    assert "返回公开目录" not in page.text
    assert "/static/admin.js?v=20261020-5" in page.text
    assert "/static/admin.js" in page.text

    unauthorized = client.get("/admin/api/models")
    assert unauthorized.status_code == 401
    assert unauthorized.json()["error"]["message"] == "Invalid admin key"

    authorized = client.get("/admin/api/models", headers=ADMIN_HEADERS)
    assert authorized.status_code == 200
    assert authorized.json()["data"]


def test_admin_models_can_be_filtered_by_provider(client: TestClient) -> None:
    options = client.get("/admin/api/options", headers=ADMIN_HEADERS).json()
    provider = next(item for item in options["providers"] if item["slug"] == "openai")

    response = client.get(
        "/admin/api/models",
        headers=ADMIN_HEADERS,
        params={"provider_id": provider["id"]},
    )

    assert response.status_code == 200
    models = response.json()["data"]
    assert models
    assert {model["provider_id"] for model in models} == {provider["id"]}


def test_admin_lists_paginate_with_inactive_records_last(client: TestClient) -> None:
    models = client.get(
        "/admin/api/models",
        headers=ADMIN_HEADERS,
        params={"limit": 100},
    ).json()["data"]
    providers = client.get(
        "/admin/api/providers",
        headers=ADMIN_HEADERS,
        params={"limit": 100},
    ).json()["data"]
    model = next(item for item in models if item["is_active"])
    provider = next(item for item in providers if item["is_active"])

    try:
        assert client.post(
            f"/admin/api/models/{model['id']}/invalidate",
            headers=ADMIN_HEADERS,
            json={"reason": "Verify inactive model ordering"},
        ).status_code == 200
        assert client.post(
            f"/admin/api/providers/{provider['id']}/invalidate",
            headers=ADMIN_HEADERS,
            json={"reason": "Verify inactive provider ordering"},
        ).status_code == 200

        model_response = client.get(
            "/admin/api/models",
            headers=ADMIN_HEADERS,
            params={"limit": 2, "page": 2},
        )
        provider_response = client.get(
            "/admin/api/providers",
            headers=ADMIN_HEADERS,
            params={"limit": 2, "page": 2},
        )
        assert model_response.status_code == 200
        assert provider_response.status_code == 200
        assert model_response.json()["page"]["size"] == 2
        assert model_response.json()["page"]["number"] == 2
        assert provider_response.json()["page"]["size"] == 2
        assert provider_response.json()["page"]["number"] == 2

        ordered_models = client.get(
            "/admin/api/models", headers=ADMIN_HEADERS, params={"limit": 100}
        ).json()["data"]
        ordered_providers = client.get(
            "/admin/api/providers", headers=ADMIN_HEADERS, params={"limit": 100}
        ).json()["data"]
        assert [item["is_active"] for item in ordered_models] == sorted(
            (item["is_active"] for item in ordered_models), reverse=True
        )
        assert [item["is_active"] for item in ordered_providers] == sorted(
            (item["is_active"] for item in ordered_providers), reverse=True
        )
        assert any(item["provider_logo_url"] for item in ordered_models)
        assert any(item["logo_url"] for item in ordered_providers)
    finally:
        client.post(
            f"/admin/api/models/{model['id']}/restore",
            headers=ADMIN_HEADERS,
            json={"reason": "Restore model after ordering test"},
        )
        client.post(
            f"/admin/api/providers/{provider['id']}/restore",
            headers=ADMIN_HEADERS,
            json={"reason": "Restore provider after ordering test"},
        )
        with SessionLocal() as session:
            session.execute(
                delete(ChangeEvent).where(
                    ChangeEvent.entity_id.in_([model["id"], provider["id"]]),
                    ChangeEvent.event_type.in_(
                        [
                            "manual_model_invalidated",
                            "manual_model_restored",
                            "manual_provider_invalidated",
                            "manual_provider_restored",
                        ]
                    ),
                )
            )
            session.commit()


def test_manual_provider_lifecycle_is_audited_and_protects_relations(
    client: TestClient,
) -> None:
    payload = {
        "slug": "manual-provider-test",
        "name": "Manual Provider Test",
        "description": "Temporary provider created by the admin contract test.",
        "headquarters": "Test Region",
        "website_url": "https://manual-provider.example.com",
        "brand_color": "#2457a6",
        "reason": "Test the provider maintenance workflow",
    }

    created = client.post("/admin/api/providers", headers=ADMIN_HEADERS, json=payload)
    assert created.status_code == 201
    provider = created.json()
    assert provider["is_active"] is True
    assert provider["model_count"] == 0
    assert client.get(f"/v1/providers/{payload['slug']}").status_code == 200

    invalidated = client.post(
        f"/admin/api/providers/{provider['id']}/invalidate",
        headers=ADMIN_HEADERS,
        json={"reason": "Hide the test provider"},
    )
    assert invalidated.status_code == 200
    assert invalidated.json()["is_active"] is False
    assert client.get(f"/v1/providers/{payload['slug']}").status_code == 404

    restored = client.post(
        f"/admin/api/providers/{provider['id']}/restore",
        headers=ADMIN_HEADERS,
        json={"reason": "Restore the test provider"},
    )
    assert restored.status_code == 200
    assert restored.json()["is_active"] is True

    payload["name"] = "Manual Provider Updated"
    payload["reason"] = "Verify audited provider editing"
    updated = client.put(
        f"/admin/api/providers/{provider['id']}",
        headers=ADMIN_HEADERS,
        json=payload,
    )
    assert updated.status_code == 200
    assert updated.json()["name"].endswith("Updated")

    options = client.get("/admin/api/options", headers=ADMIN_HEADERS).json()
    linked_provider = next(item for item in options["providers"] if item["slug"] == "openai")
    protected_delete = client.request(
        "DELETE",
        f"/admin/api/providers/{linked_provider['id']}",
        headers=ADMIN_HEADERS,
        json={"reason": "Verify linked provider protection"},
    )
    assert protected_delete.status_code == 422
    assert "cannot be deleted" in protected_delete.json()["error"]["message"]

    deleted = client.request(
        "DELETE",
        f"/admin/api/providers/{provider['id']}",
        headers=ADMIN_HEADERS,
        json={"reason": "Remove the provider contract test record"},
    )
    assert deleted.status_code == 204
    assert client.get(f"/v1/providers/{payload['slug']}").status_code == 404

    with SessionLocal() as session:
        event_types = set(
            session.scalars(
                select(ChangeEvent.event_type).where(ChangeEvent.entity_id == provider["id"])
            ).all()
        )
    assert {
        "manual_provider_created",
        "manual_provider_invalidated",
        "manual_provider_restored",
        "manual_provider_updated",
        "manual_provider_deleted",
    } <= event_types
    with SessionLocal() as session:
        session.execute(delete(ChangeEvent).where(ChangeEvent.entity_id == provider["id"]))
        session.commit()


def test_manual_model_lifecycle_is_audited_and_controls_publication(
    client: TestClient,
) -> None:
    options = client.get("/admin/api/options", headers=ADMIN_HEADERS).json()
    provider = next(item for item in options["providers"] if item["slug"] == "openai")
    family = next(
        item for item in options["families"] if item["provider_id"] == provider["id"]
    )
    channel = next(
        item for item in options["channels"] if item["provider_id"] == provider["id"]
    )
    source = next(
        item for item in options["sources"] if item["provider_id"] == provider["id"]
    )
    payload = {
        "provider_id": provider["id"],
        "family_id": family["id"],
        "source_id": source["id"],
        "channel_id": channel["id"],
        "external_id": "manual-fallback-test",
        "slug": "manual-fallback-test",
        "display_name": "Manual Fallback Test",
        "version_name": "Manual Fallback Test 1",
        "description": "Temporary record created by the admin contract test.",
        "release_date": "2025-05-08",
        "lifecycle_status": "active",
        "model_type": "generative",
        "context_window": 8192,
        "max_output_tokens": 2048,
        "input_modalities": ["text"],
        "output_modalities": ["text"],
        "weight_access": "closed",
        "license_name": None,
        "offering_id": None,
        "api_model_id": "manual-fallback-test",
        "id_type": "fixed",
        "offering_status": "active",
        "reason": "Test the manual fallback workflow",
    }

    created = client.post("/admin/api/models", headers=ADMIN_HEADERS, json=payload)
    assert created.status_code == 201
    model = created.json()
    assert model["is_active"] is True

    public = client.get(f"/v1/model-versions/{model['id']}")
    assert public.status_code == 200
    assert public.json()["display_name"] == payload["display_name"]

    invalidated = client.post(
        f"/admin/api/models/{model['id']}/invalidate",
        headers=ADMIN_HEADERS,
        json={"reason": "Hide the test record"},
    )
    assert invalidated.status_code == 200
    assert invalidated.json()["is_active"] is False
    assert client.get(f"/v1/model-versions/{model['id']}").status_code == 404

    restored = client.post(
        f"/admin/api/models/{model['id']}/restore",
        headers=ADMIN_HEADERS,
        json={"reason": "Restore the test record"},
    )
    assert restored.status_code == 200
    assert restored.json()["is_active"] is True

    payload["display_name"] = "Manual Fallback Test Updated"
    payload["offering_id"] = model["offering"]["id"]
    payload["reason"] = "Verify audited editing"
    updated = client.put(
        f"/admin/api/models/{model['id']}", headers=ADMIN_HEADERS, json=payload
    )
    assert updated.status_code == 200
    assert updated.json()["display_name"].endswith("Updated")

    deleted = client.request(
        "DELETE",
        f"/admin/api/models/{model['id']}",
        headers=ADMIN_HEADERS,
        json={"reason": "Remove the contract test record"},
    )
    assert deleted.status_code == 204
    assert client.get(f"/v1/model-versions/{model['id']}").status_code == 404

    with SessionLocal() as session:
        event_types = set(
            session.scalars(
                select(ChangeEvent.event_type).where(ChangeEvent.entity_id == model["id"])
            ).all()
        )
    assert {
        "manual_model_created",
        "manual_model_invalidated",
        "manual_model_restored",
        "manual_model_updated",
        "manual_model_deleted",
    } <= event_types
    with SessionLocal() as session:
        session.execute(delete(ChangeEvent).where(ChangeEvent.entity_id == model["id"]))
        session.commit()
