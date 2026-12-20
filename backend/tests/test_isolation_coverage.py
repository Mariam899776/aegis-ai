"""Guard: a new tenant-owned table cannot ship without an isolation test.

Every model with an ``organization_id`` column must appear in
:data:`ISOLATION_COVERAGE`, and each listed entry must name the test module that
exercises it across tenants. Adding a tenant table without adding it here fails
this test, which is the cheapest way to stop the next one from being forgotten.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db import models  # noqa: F401  (registers every model)
from app.db.base import Base

pytestmark = pytest.mark.unit

#: table name -> test module that proves cross-tenant isolation for it
ISOLATION_COVERAGE: dict[str, str] = {
    "documents": "tests/test_tenant_isolation.py",
    "document_permissions": "tests/test_tenant_isolation.py",
    "roles": "tests/test_tenant_isolation.py",
    "memberships": "tests/test_tenant_isolation.py",
    "audit_logs": "tests/test_tenant_isolation.py",  # via GET /audit/logs
    "document_pages": "tests/test_tenant_isolation.py",
    "chunks": "tests/test_tenant_isolation.py",
    "ingestion_jobs": "tests/test_tenant_isolation.py",
    "chunk_embeddings": "tests/test_vector_store.py",
    "conversations": "tests/test_chat_api.py",
    "messages": "tests/test_chat_api.py",
    "claims": "tests/test_chat_api.py",
    "entities": "tests/test_graph.py",
    "entity_aliases": "tests/test_graph.py",
    "relationships": "tests/test_graph.py",
    "agent_runs": "tests/test_agent_runs.py",
    "risk_items": "tests/test_risk.py",
}


def tenant_scoped_tables() -> set[str]:
    return {
        table.name for table in Base.metadata.sorted_tables if "organization_id" in table.columns
    }


def test_every_tenant_scoped_table_is_registered() -> None:
    missing = tenant_scoped_tables() - set(ISOLATION_COVERAGE)
    assert not missing, (
        f"tenant-scoped tables without an isolation test: {sorted(missing)}. "
        "Add the table to ISOLATION_COVERAGE and cover it in test_tenant_isolation.py."
    )


def test_registry_has_no_stale_entries() -> None:
    stale = set(ISOLATION_COVERAGE) - tenant_scoped_tables()
    assert not stale, f"ISOLATION_COVERAGE lists tables that no longer exist: {sorted(stale)}"


def test_each_registry_entry_names_an_existing_test_module() -> None:
    root = Path(__file__).resolve().parents[1]
    for table, module in ISOLATION_COVERAGE.items():
        path = root / module
        assert path.exists(), f"{table} points at a missing test module: {module}"
        assert (
            "organization" in path.read_text().lower()
        ), f"{module} does not mention organizations"
