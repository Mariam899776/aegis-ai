"""Model registry.

ORM models are imported here so that ``Base.metadata`` is complete for Alembic
autogenerate. Domain models are added in Milestone 2 onwards; the table design
they implement is documented in docs/DATABASE.md.
"""

from __future__ import annotations

from app.db.base import Base

__all__ = ["Base"]
