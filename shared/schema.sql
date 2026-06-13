CREATE TABLE IF NOT EXISTS jobs (
    id                  BIGSERIAL PRIMARY KEY,
    source              TEXT        NOT NULL,
    external_id         TEXT        NOT NULL,
    url                 TEXT        NOT NULL,
    company             TEXT        NOT NULL DEFAULT '',
    role                TEXT        NOT NULL DEFAULT '',
    location            TEXT        NOT NULL DEFAULT '',
    contract_type       TEXT        NOT NULL DEFAULT '',
    seniority           TEXT        NOT NULL DEFAULT '',
    salary              TEXT        NOT NULL DEFAULT '',
    language            TEXT        NOT NULL DEFAULT 'fr',
    jd_text             TEXT        NOT NULL DEFAULT '',
    jd_summary          TEXT        NOT NULL DEFAULT '',
    apply_url           TEXT        NOT NULL DEFAULT '',
    closes_at           DATE,
    fit_score           SMALLINT    NOT NULL DEFAULT 0,        -- 1..5; 0 = unscored
    fit_reason          TEXT        NOT NULL DEFAULT '',
    shortlist_msg_id    BIGINT,                                -- Telegram message id, for callback updates
    discovered_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source, external_id)
);

-- Idempotent additions for existing deployments
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS fit_score SMALLINT NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS fit_reason TEXT NOT NULL DEFAULT '';
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS shortlist_msg_id BIGINT;

CREATE INDEX IF NOT EXISTS jobs_discovered_idx ON jobs (discovered_at DESC);
CREATE INDEX IF NOT EXISTS jobs_company_role_idx ON jobs (lower(company), lower(role));

CREATE TABLE IF NOT EXISTS applications (
    id                   BIGSERIAL PRIMARY KEY,
    job_id               BIGINT REFERENCES jobs(id) ON DELETE CASCADE,
    base_cv              TEXT        NOT NULL DEFAULT '',
    tailored_cv_path     TEXT        NOT NULL DEFAULT '',
    cover_letter_path    TEXT        NOT NULL DEFAULT '',
    outbox_dir           TEXT        NOT NULL DEFAULT '',
    status               TEXT        NOT NULL DEFAULT 'discovered',
    confirmation_msg_id  BIGINT,                                  -- Telegram message id of the confirm card
    recruiter_email      TEXT        NOT NULL DEFAULT '',
    email_subject        TEXT        NOT NULL DEFAULT '',
    email_body           TEXT        NOT NULL DEFAULT '',
    gmail_draft_id       TEXT        NOT NULL DEFAULT '',
    applied_at           TIMESTAMPTZ,
    follow_up_at         DATE,
    response_at          TIMESTAMPTZ,
    notes                TEXT        NOT NULL DEFAULT '',
    UNIQUE (job_id)
);

-- Idempotent additions for existing deployments
ALTER TABLE applications ADD COLUMN IF NOT EXISTS confirmation_msg_id BIGINT;
ALTER TABLE applications ADD COLUMN IF NOT EXISTS recruiter_email TEXT NOT NULL DEFAULT '';
ALTER TABLE applications ADD COLUMN IF NOT EXISTS email_subject TEXT NOT NULL DEFAULT '';
ALTER TABLE applications ADD COLUMN IF NOT EXISTS email_body TEXT NOT NULL DEFAULT '';
ALTER TABLE applications ADD COLUMN IF NOT EXISTS gmail_draft_id TEXT NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS applications_status_idx ON applications (status);

CREATE TABLE IF NOT EXISTS state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw_snapshots (
    id              BIGSERIAL PRIMARY KEY,
    source          TEXT        NOT NULL,
    url             TEXT        NOT NULL,
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    body            TEXT        NOT NULL
);
