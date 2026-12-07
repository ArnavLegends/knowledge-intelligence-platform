"""Regression coverage for workspace-bound document maintenance."""

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.workspace_registry import WorkspaceRegistry, get_workspace_registry
from app.main import app
from app.services.analytics.engine import StructuredDataEngine
from app.services.indexing.service import get_indexing_service


def test_workspace_reindex_checks_the_authenticated_workspace(tmp_path):
    class IndexingService:
        def reindex_workspace(self, workspace_id):
            return {
                "workspace_id": workspace_id,
                "total_documents": 0,
                "reindexed": 0,
                "skipped_legacy": 0,
                "failed": 0,
            }

    registry = WorkspaceRegistry(tmp_path / "workspaces.db")
    alpha, token = registry.create_workspace("Alpha")
    beta, _ = registry.create_workspace("Beta")
    app.dependency_overrides[get_indexing_service] = IndexingService
    app.dependency_overrides[get_settings] = lambda: Settings(
        workspace_auth_enforce=True
    )
    app.dependency_overrides[get_workspace_registry] = lambda: registry
    try:
        client = TestClient(
            app,
            headers={
                "X-KIP-Workspace-ID": alpha["workspace_id"],
                "X-KIP-Workspace-Token": token,
            },
        )
        assert (
            client.post(
                f"/api/v1/workspaces/{alpha['workspace_id']}/reindex"
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/workspaces/{beta['workspace_id']}/reindex"
            ).status_code
            == 403
        )
    finally:
        for dependency in (get_indexing_service, get_settings, get_workspace_registry):
            app.dependency_overrides.pop(dependency, None)


def test_quarterly_revenue_acceptance_fixture():
    engine = StructuredDataEngine()
    content = b"Quarter,Revenue\nQ1,12\nQ2,15\nQ3,18\nQ4,21\n"
    stats = engine.describe_dataset(content, "revenue.csv").values["numeric_summary"][
        "Revenue"
    ]
    assert {key: stats[key] for key in ("sum", "mean", "median", "min", "max")} == {
        "sum": 66,
        "mean": 16.5,
        "median": 16.5,
        "min": 12,
        "max": 21,
    }
    periods = engine.period_comparison(content, "revenue.csv", "Quarter", "Revenue")
    assert periods.values["highest_period"] == "Q4"
    assert periods.values["growth_percent"] == 75
    assert [row["change_percent"] for row in periods.table_rows] == [
        None,
        25,
        20,
        16.67,
    ]


def test_recovery_token_authenticates_the_same_workspace_after_registry_reopen(
    tmp_path,
):
    db = tmp_path / "workspace.db"
    registry = WorkspaceRegistry(db)
    workspace, original = registry.create_workspace("Persistent workspace")
    other, _ = registry.create_workspace("Other workspace")
    ws_id = workspace["workspace_id"]
    recovery = registry.create_recovery_token(ws_id)

    reopened = WorkspaceRegistry(db)
    assert reopened.verify_token(ws_id, recovery)
    assert reopened.verify_token(ws_id, original)
    assert not reopened.verify_token(other["workspace_id"], recovery)
    assert reopened.revoke_workspace(ws_id)
    assert not reopened.verify_token(ws_id, recovery)
