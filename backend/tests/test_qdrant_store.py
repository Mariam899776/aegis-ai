"""The Qdrant vector store, against a real Qdrant server.

The test starts the server itself when the binary is available and skips with a
stated reason when it is not, so a machine without Qdrant reports a skip rather
than a failure that hides the rest of the suite. CI installs the binary, so the
Qdrant path is exercised there too.
"""

from __future__ import annotations

import os
import pathlib
import socket
import subprocess
import time
import uuid

import pytest

from app.services.vector.base import VectorPoint

pytestmark = pytest.mark.integration

BINARY = os.environ.get("AEGIS_QDRANT_BINARY", "/tmp/qdrant")  # noqa: S108 - a local binary


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def qdrant_url(tmp_path_factory) -> str:
    if not pathlib.Path(BINARY).exists():
        pytest.skip(f"Qdrant binary not found at {BINARY}; set AEGIS_QDRANT_BINARY")
    port = _free_port()
    grpc_port = _free_port()
    work = tmp_path_factory.mktemp("qdrant")
    env = dict(
        os.environ,
        QDRANT__SERVICE__HTTP_PORT=str(port),
        QDRANT__SERVICE__GRPC_PORT=str(grpc_port),
        QDRANT__STORAGE__STORAGE_PATH=str(work / "storage"),
        QDRANT__TELEMETRY_DISABLED="true",
    )
    process = subprocess.Popen(  # noqa: S603 - a fixed local binary path
        [BINARY], cwd=str(work), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                break
        except OSError:
            if process.poll() is not None:
                output = process.stdout.read().decode() if process.stdout else ""
                pytest.fail(f"Qdrant exited during startup: {output[-800:]}")
            time.sleep(0.2)
    else:
        process.kill()
        pytest.fail("Qdrant did not open its port within 30 seconds")
    yield url
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:  # pragma: no cover - defensive
        process.kill()


@pytest.fixture
def store(qdrant_url: str):
    from app.services.vector.qdrant_store import QdrantVectorStore

    collection = f"aegis_test_{uuid.uuid4().hex[:10]}"
    return QdrantVectorStore(url=qdrant_url, collection=collection)


def _point(org: uuid.UUID, doc: uuid.UUID, vector: list[float]) -> VectorPoint:
    return VectorPoint(
        chunk_id=uuid.uuid4(),
        document_id=doc,
        organization_id=org,
        vector=vector,
        payload={"page_from": 1, "page_to": 1},
    )


def test_collection_is_created_with_the_model_dimensions(store) -> None:
    store.ensure_ready(384)
    store.ensure_ready(384)  # idempotent
    with pytest.raises(RuntimeError, match="Re-index after a model change"):
        store.ensure_ready(768)


def test_upsert_and_search_return_the_nearest_chunk(store) -> None:
    store.ensure_ready(3)
    org, doc = uuid.uuid4(), uuid.uuid4()
    near = _point(org, doc, [1.0, 0.0, 0.0])
    far = _point(org, doc, [0.0, 1.0, 0.0])
    assert store.upsert([near, far]) == 2

    hits = store.search(organization_id=org, vector=[1.0, 0.1, 0.0], limit=2)
    assert hits[0].chunk_id == near.chunk_id
    assert hits[0].score > hits[1].score


def test_the_tenant_filter_is_applied_inside_the_query(store) -> None:
    store.ensure_ready(2)
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    mine = _point(org_a, uuid.uuid4(), [1.0, 0.0])
    theirs = _point(org_b, uuid.uuid4(), [1.0, 0.0])
    store.upsert([mine, theirs])

    hits = store.search(organization_id=org_a, vector=[1.0, 0.0], limit=10)
    assert [hit.chunk_id for hit in hits] == [mine.chunk_id]
    assert store.count(org_a) == 1
    assert store.count(org_b) == 1


def test_document_scope_and_delete(store) -> None:
    store.ensure_ready(2)
    org, doc_a, doc_b = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    store.upsert([_point(org, doc_a, [1.0, 0.0]), _point(org, doc_b, [1.0, 0.0])])

    scoped = store.search(organization_id=org, vector=[1.0, 0.0], limit=10, document_ids=[doc_a])
    assert len(scoped) == 1
    assert scoped[0].document_id == doc_a

    assert store.delete_document(org, doc_a) == 1
    assert store.count(org) == 1
