-- Phase 0, step 4: core tables for the LLM tutor
-- PostgreSQL + pgvector keeps what it is good at: the book_chunks vector store
-- (the retrieval source the graph pipeline is grounded in) and the tutor's
-- runtime tables. The generated knowledge graph itself is stored in Neo4j
-- (see knowledge_graph/stages/stage_08_review_publish/neo4j_store.py): (:GraphVersion),
-- (:Topic), (:Atom)-[:PREREQUISITE_OF]->(:Atom). The graph_versions / nodes /
-- edges tables are gone — graph_version / node_id columns below reference the
-- Neo4j graph and are joined at the application layer.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- gen_random_uuid()

-- ---------- Uploaded PDF chunks ----------
-- The backend writes these after stage_00_chunking and the graph pipeline reads
-- them with pgvector similarity search. Neo4j remains the graph store.
CREATE TABLE IF NOT EXISTS book_chunks (
    id              serial PRIMARY KEY,
    chunk_id        varchar(100) UNIQUE NOT NULL,
    source_id       varchar(64),
    source_title    varchar(255),
    page_number     integer NOT NULL,
    content         text NOT NULL,
    token_count     integer NOT NULL,
    embedding       vector(1024)
);
CREATE INDEX IF NOT EXISTS book_chunks_embedding_idx
    ON book_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS book_chunks_source_id_idx ON book_chunks (source_id);

-- ---------- Items (questions) ----------
CREATE TABLE items (
    item_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    node_id         text NOT NULL,                    -- Neo4j (:Atom).node_id
    graph_version   integer NOT NULL,                 -- Neo4j (:GraphVersion).version
    style           text NOT NULL CHECK (style IN ('conceptual', 'application')),
    kind            text NOT NULL CHECK (kind IN ('mcq', 'open')),
    stem            text NOT NULL,
    options         jsonb,            -- mcq: [{key, text}]
    correct_answer  text,             -- never sent to the teacher LLM
    rubric          jsonb,            -- open: [{criterion, max_points}]
    distractor_map  jsonb,            -- mcq: {option_key: misconception_id}
    difficulty_init real NOT NULL,    -- from difficulty_weight (logit or Elo scale)
    elo_rating      real NOT NULL DEFAULT 1000,
    n_answers       integer NOT NULL DEFAULT 0,
    verified        boolean NOT NULL DEFAULT false,   -- passed solver check / human review
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX items_node_idx ON items (graph_version, node_id);

-- ---------- Learners ----------
CREATE TABLE learners (
    learner_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at     timestamptz NOT NULL DEFAULT now(),
    graph_version   integer NOT NULL,                 -- Neo4j (:GraphVersion).version
    profile        jsonb NOT NULL DEFAULT '{}',   -- onboarding answers (minimal data only)
    goal           jsonb NOT NULL DEFAULT '{}',   -- target nodes / free-text goal
    elo_rating     real NOT NULL DEFAULT 1000
);

-- ---------- Per-learner, per-node state ----------
CREATE TABLE node_state (
    learner_id         uuid NOT NULL REFERENCES learners(learner_id),
    node_id            text NOT NULL,                 -- Neo4j (:Atom).node_id
    graph_version      integer NOT NULL,
    p_l                real NOT NULL CHECK (p_l BETWEEN 0.01 AND 0.99),   -- BKT mastery
    n_observations     integer NOT NULL DEFAULT 0,
    consecutive_fails  integer NOT NULL DEFAULT 0,
    last_attempt_at    timestamptz,
    -- FSRS card state (null until the node is first mastered)
    fsrs_state         smallint,
    fsrs_stability     real,
    fsrs_difficulty    real,
    fsrs_due           timestamptz,
    fsrs_last_review   timestamptz,
    PRIMARY KEY (learner_id, node_id, graph_version)
);
CREATE INDEX node_state_due_idx ON node_state (learner_id, fsrs_due)
    WHERE fsrs_due IS NOT NULL;

-- ---------- Events (append-only log) ----------
CREATE TABLE events (
    event_id       bigserial PRIMARY KEY,
    ts             timestamptz NOT NULL DEFAULT now(),
    learner_id     uuid REFERENCES learners(learner_id),   -- null for system/graph-build events
    type           text NOT NULL,       -- e.g. answer, diagnosis, decision, llm_teach, llm_judge
    payload        jsonb NOT NULL,
    graph_version  integer,             -- Neo4j (:GraphVersion).version, when relevant
    model_version  text,
    prompt_version text
);
CREATE INDEX events_learner_ts_idx ON events (learner_id, ts);
CREATE INDEX events_type_idx ON events (type);

-- Enforce append-only: block UPDATE and DELETE on events
CREATE FUNCTION events_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'events table is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER events_no_update_delete
    BEFORE UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION events_append_only();
