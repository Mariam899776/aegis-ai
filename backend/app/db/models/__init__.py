"""Model registry.

Imported by Alembic and by the application so that ``Base.metadata`` is complete.
Order matters only for readability; SQLAlchemy resolves the foreign keys itself.
"""

from __future__ import annotations

from app.db.base import Base
from app.db.models.agent import AgentRun
from app.db.models.audit import AuditLog
from app.db.models.conversation import Claim, Conversation, Message
from app.db.models.document import Document, DocumentPermission
from app.db.models.embedding import ChunkEmbedding
from app.db.models.enums import (
    ActorType,
    AgentRunStatus,
    AuditOutcome,
    DocumentPermissionLevel,
    DocumentStatus,
    DocumentType,
    IngestionStage,
    IngestionStatus,
    Permission,
    RiskStatus,
    RoleName,
    SubjectType,
)
from app.db.models.graph import Entity, EntityAlias, Relationship
from app.db.models.ingestion import Chunk, DocumentPage, IngestionJob
from app.db.models.organization import Organization, slugify
from app.db.models.risk import RiskItem
from app.db.models.role import Membership, Role
from app.db.models.user import RefreshToken, User

__all__ = [
    "ActorType",
    "AgentRun",
    "AgentRunStatus",
    "AuditLog",
    "AuditOutcome",
    "Base",
    "Chunk",
    "Claim",
    "Conversation",
    "Entity",
    "EntityAlias",
    "Relationship",
    "Message",
    "ChunkEmbedding",
    "Document",
    "DocumentPage",
    "DocumentPermission",
    "DocumentPermissionLevel",
    "DocumentStatus",
    "DocumentType",
    "IngestionJob",
    "IngestionStage",
    "IngestionStatus",
    "Membership",
    "Organization",
    "Permission",
    "RefreshToken",
    "RiskItem",
    "RiskStatus",
    "Role",
    "RoleName",
    "SubjectType",
    "User",
    "slugify",
]
