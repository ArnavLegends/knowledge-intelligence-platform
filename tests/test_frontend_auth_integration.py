"""Integration tests for frontend-to-backend workspace authentication contract."""

from __future__ import annotations

from unittest.mock import patch

import pytest
import streamlit as st
from fastapi.testclient import TestClient
from frontend.app import _get_headers, _provision_workspace, _reset_workspace_state

from app.core.config import Settings, get_settings
from app.core.workspace_registry import WorkspaceRegistry, get_workspace_registry
from app.main import app


@pytest.fixture()
def auth_client(tmp_path):
    """FastAPI TestClient with workspace_auth_enforce=True and isolated registry."""
    db_path = tmp_path / "workspaces.db"
    registry = WorkspaceRegistry(db_path=db_path)
    settings = Settings(
        _env_file=None,
        workspace_auth_enforce=True,
        admin_api_key="test-admin-secret-key",
        workspace_db_path=str(db_path),
    )

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_workspace_registry] = lambda: registry
    try:
        with TestClient(app) as client:
            yield client, registry
    finally:
        app.dependency_overrides.clear()


def test_frontend_provision_and_authenticated_requests(auth_client):
    """Frontend provisioning obtains credentials accepted by protected endpoints."""
    client, registry = auth_client

    with patch("frontend.app.requests.post") as mock_post:

        def _forward_post(url, json=None, headers=None, timeout=None):
            path = "/api/v1/workspaces"
            return client.post(path, json=json, headers=headers)

        mock_post.side_effect = _forward_post
        ok, data = _provision_workspace(
            name="Integration WS", admin_key="test-admin-secret-key"
        )

    assert ok is True
    assert isinstance(data, dict)
    ws_id = data["workspace_id"]
    ws_token = data["token"]

    # Simulate frontend session state
    st.session_state["workspace_id"] = ws_id
    st.session_state["workspace_token"] = ws_token
    headers = _get_headers()

    assert headers["X-KIP-Workspace-ID"] == ws_id
    assert headers["X-KIP-Workspace-Token"] == ws_token

    # Metadata listing must work without constructing an AI client.
    with patch(
        "app.services.embeddings.service.EmbeddingManager",
        side_effect=AssertionError("Listing documents must not initialize embeddings"),
    ):
        resp = client.get("/api/v1/documents", headers=headers)
    assert resp.status_code == 200

    # Missing token is rejected with 401
    resp_missing = client.get(
        "/api/v1/documents", headers={"X-KIP-Workspace-ID": ws_id}
    )
    assert resp_missing.status_code == 401

    # Invalid token is rejected with 403
    resp_invalid = client.get(
        "/api/v1/documents",
        headers={"X-KIP-Workspace-ID": ws_id, "X-KIP-Workspace-Token": "wrong-token"},
    )
    assert resp_invalid.status_code == 403

    # Revoked workspace is rejected with 403
    assert registry.revoke_workspace(ws_id) is True
    resp_revoked = client.get("/api/v1/documents", headers=headers)
    assert resp_revoked.status_code == 403


def test_reset_workspace_state_clears_ui_state():
    """Switching workspaces resets all workspace-specific UI state."""
    st.session_state["workspace_id"] = "ws_new_12345678"
    st.session_state["uploaded_docs"] = [{"document_id": "doc-1"}]
    st.session_state["last_answer"] = "Old answer"
    st.session_state["last_sources"] = [{"id": "s1"}]
    st.session_state["last_query"] = "Old query"
    st.session_state["last_query_error"] = "Old error"
    st.session_state["query_key_version"] = 0
    st.session_state["last_index_result"] = {"ok": True}
    st.session_state["last_index_results"] = [{"ok": True}]

    _reset_workspace_state()

    assert st.session_state["uploaded_docs"] == []
    assert st.session_state["last_answer"] is None
    assert st.session_state["last_sources"] == []
    assert st.session_state["last_query"] == ""
    assert st.session_state["last_query_error"] is None
    assert st.session_state["query_key_version"] == 1
    assert st.session_state["docs_loaded_for_ws"] == "ws_new_12345678"
    assert st.session_state["last_index_result"] is None
    assert st.session_state["last_index_results"] == []


def test_local_workspace_provisioning_endpoint(tmp_path):
    """POST /api/v1/workspaces/local works only when allow_local_provisioning=True."""
    db_path = tmp_path / "workspaces.db"
    registry = WorkspaceRegistry(db_path=db_path)
    disabled_settings = Settings(
        _env_file=None,
        workspace_auth_enforce=True,
        allow_local_provisioning=False,
        workspace_db_path=str(db_path),
    )
    app.dependency_overrides[get_settings] = lambda: disabled_settings
    app.dependency_overrides[get_workspace_registry] = lambda: registry
    try:
        with TestClient(app) as client:
            r_off = client.post(
                "/api/v1/workspaces/local",
                json={"name": "My Knowledge Workspace"},
            )
            assert r_off.status_code == 403
    finally:
        app.dependency_overrides.clear()

    enabled_settings = Settings(
        _env_file=None,
        workspace_auth_enforce=True,
        allow_local_provisioning=True,
        deployment_profile="local",
        workspace_db_path=str(db_path),
    )
    app.dependency_overrides[get_settings] = lambda: enabled_settings
    app.dependency_overrides[get_workspace_registry] = lambda: registry
    try:
        with TestClient(
            app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 49152)
        ) as client:
            blocked = client.post(
                "/api/v1/workspaces/local",
                json={"name": "My Knowledge Workspace"},
                headers={"Origin": "https://example.invalid"},
            )
            assert blocked.status_code == 403
            r_on = client.post(
                "/api/v1/workspaces/local",
                json={"name": "My Knowledge Workspace"},
                headers={"Origin": "http://127.0.0.1:5173"},
            )
            assert r_on.status_code == 200
            data = r_on.json()
            assert data["workspace_id"]
            assert data["token"]
            r_docs = client.get(
                "/api/v1/documents",
                headers={
                    "X-KIP-Workspace-ID": data["workspace_id"],
                    "X-KIP-Workspace-Token": data["token"],
                },
            )
            assert r_docs.status_code == 200
    finally:
        app.dependency_overrides.clear()
