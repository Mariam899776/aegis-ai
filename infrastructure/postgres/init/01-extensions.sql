-- Extensions needed by demo mode and by audit/analytics queries.
-- pgvector powers dense retrieval when Qdrant is not available;
-- pg_trgm supports fuzzy entity-name matching during resolution.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
