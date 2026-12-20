"""Closed value sets stored in the database.

Python enums rather than free strings: a typo becomes an import error instead of
a row that silently never matches a filter. Postgres enum types are created by
the migration, so the database rejects invalid values too.
"""

from __future__ import annotations

import enum

from sqlalchemy import Enum as SAEnum


class RoleName(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    ANALYST = "analyst"
    VIEWER = "viewer"


class Permission(str, enum.Enum):
    """Every permission the platform recognises.

    Wildcards are expanded by :func:`app.core.permissions.expand`; they are never
    stored in the database.
    """

    DOCUMENTS_READ = "documents:read"
    DOCUMENTS_WRITE = "documents:write"
    DOCUMENTS_MANAGE = "documents:manage"
    USERS_READ = "users:read"
    USERS_WRITE = "users:write"
    ROLES_READ = "roles:read"
    ROLES_WRITE = "roles:write"
    ORGANIZATION_READ = "organization:read"
    ORGANIZATION_WRITE = "organization:write"
    AUDIT_READ = "audit:read"
    CHAT_USE = "chat:use"
    RISKS_READ = "risks:read"
    RISKS_WRITE = "risks:write"
    EVALUATION_READ = "evaluation:read"
    EVALUATION_RUN = "evaluation:run"


class SubjectType(str, enum.Enum):
    USER = "user"
    ROLE = "role"


class DocumentPermissionLevel(str, enum.Enum):
    """Ordered: read < write < manage."""

    READ = "read"
    WRITE = "write"
    MANAGE = "manage"


class DocumentType(str, enum.Enum):
    CONTRACT = "contract"
    FINANCIAL_REPORT = "financial_report"
    PROJECT_DOC = "project_doc"
    SUPPLIER_REPORT = "supplier_report"
    INCIDENT_REPORT = "incident_report"
    SAFETY_POLICY = "safety_policy"
    TECHNICAL_MANUAL = "technical_manual"
    COMPLIANCE_DOC = "compliance_doc"
    PROCEDURE = "procedure"
    AUDIT_REPORT = "audit_report"
    OTHER = "other"


class DocumentStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    VALIDATING = "validating"
    PARSING = "parsing"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    INDEXED = "indexed"
    FAILED = "failed"
    QUARANTINED = "quarantined"


class IngestionStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class AgentRunStatus(str, enum.Enum):
    """Where an agent run stands.

    ``awaiting_approval`` is a real state rather than a flag: a run that has stopped
    for a human has to be findable, resumable and countable, and a run that ended
    without answering is ``abstained``, never ``answered`` with empty text.
    """

    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    ANSWERED = "answered"
    ABSTAINED = "abstained"
    FAILED = "failed"


class RiskStatus(str, enum.Enum):
    """Where a risk stands in review.

    ``open`` is the only state a machine can put a risk into. Everything after it is a
    human decision, recorded with who made it and when, so a dismissed risk can be
    asked about later.
    """

    OPEN = "open"
    REVIEWING = "reviewing"
    ACCEPTED = "accepted"
    MITIGATED = "mitigated"
    DISMISSED = "dismissed"


class IngestionStage(str, enum.Enum):
    QUEUED = "queued"
    VALIDATING = "validating"
    PARSING = "parsing"
    OCR = "ocr"
    CHUNKING = "chunking"
    INDEXING = "indexing"
    DONE = "done"


class AuditOutcome(str, enum.Enum):
    SUCCESS = "success"
    DENIED = "denied"
    ERROR = "error"


class ActorType(str, enum.Enum):
    USER = "user"
    SYSTEM = "system"
    API_KEY = "api_key"


def pg_enum(enum_class: type[enum.Enum], name: str) -> SAEnum:
    """PostgreSQL enum type storing ``.value`` rather than the member name.

    Without ``values_callable`` SQLAlchemy stores ``CONTRACT``; the database would
    then disagree with the API and the documentation, which both use
    ``contract``. One definition, used by every enum column.
    """
    return SAEnum(
        enum_class,
        name=name,
        values_callable=lambda members: [str(member.value) for member in members],
        native_enum=True,
    )
