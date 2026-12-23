-- Apply once as the migration owner. Provision estim_app separately, without ownership or BYPASSRLS.
BEGIN;
CREATE SCHEMA estim;
SET LOCAL search_path = estim, pg_catalog;

CREATE TABLE firms (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL);
CREATE TABLE people (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    issuer text NOT NULL, uid text NOT NULL, UNIQUE (issuer, uid)
);
CREATE TABLE memberships (
    firm uuid REFERENCES firms, person uuid REFERENCES people,
    role text NOT NULL CHECK (role IN ('admin', 'member')),
    PRIMARY KEY (firm, person)
);
CREATE TABLE invitations (
    digest text PRIMARY KEY, firm uuid NOT NULL REFERENCES firms, person uuid NOT NULL REFERENCES people,
    expires timestamptz NOT NULL, UNIQUE (firm, person)
);
CREATE TABLE logins (
    digest text PRIMARY KEY, id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    person uuid NOT NULL REFERENCES people, email text NOT NULL,
    since bigint NOT NULL, checked bigint NOT NULL, expires timestamptz NOT NULL
);
CREATE INDEX ON logins (person);
CREATE TABLE tenders (
    firm uuid NOT NULL REFERENCES firms, id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL, managed boolean NOT NULL DEFAULT false, run_id text CHECK (run_id ~ '^[A-Za-z0-9_-]+$'),
    imported boolean NOT NULL DEFAULT false CHECK (NOT imported OR (NOT managed AND run_id IS NOT NULL)),
    UNIQUE (firm, id)
);
CREATE TABLE assignments (
    firm uuid, tender uuid, person uuid, role text NOT NULL CHECK (role IN ('viewer', 'editor', 'owner')),
    PRIMARY KEY (firm, tender, person),
    FOREIGN KEY (firm, tender) REFERENCES tenders (firm, id) ON DELETE RESTRICT,
    FOREIGN KEY (firm, person) REFERENCES memberships ON DELETE CASCADE
);
CREATE INDEX ON assignments (person);
CREATE TABLE changes (
    seq bigint GENERATED ALWAYS AS IDENTITY, firm uuid, tender uuid, id uuid,
    run_id text NOT NULL, at timestamptz NOT NULL DEFAULT clock_timestamp(), kind text NOT NULL, key text NOT NULL,
    value jsonb NOT NULL, author uuid NOT NULL REFERENCES people, who text NOT NULL, post jsonb NOT NULL,
    PRIMARY KEY (firm, tender, id),
    FOREIGN KEY (firm, tender) REFERENCES tenders (firm, id) ON DELETE RESTRICT
);

-- Owner-only recovery records. A deletion of any original excludes the entire
-- tender and all derived content. Keep the exclusion even after physical purge.
CREATE TABLE recovery_exclusions (
    firm uuid NOT NULL, tender uuid PRIMARY KEY, version uuid, at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE legacy_removals (slug text, at text, who text NOT NULL, PRIMARY KEY (slug, at));
CREATE TABLE legacy_imports (
    firm uuid NOT NULL, tender uuid PRIMARY KEY, slug text UNIQUE NOT NULL, inventory jsonb NOT NULL,
    FOREIGN KEY (firm, tender) REFERENCES tenders (firm, id)
);
ALTER TABLE recovery_exclusions ENABLE ROW LEVEL SECURITY;
ALTER TABLE legacy_removals ENABLE ROW LEVEL SECURITY;
ALTER TABLE legacy_imports ENABLE ROW LEVEL SECURITY;

-- Only the estimate screen's files are published. Even a direct application-role
-- query is restricted to the assigned tender's current pin.
CREATE TABLE legacy_runs (
    firm uuid, tender uuid, run_id text, summary jsonb NOT NULL, hashes jsonb NOT NULL,
    PRIMARY KEY (firm, tender, run_id), FOREIGN KEY (firm, tender) REFERENCES tenders (firm, id)
);
CREATE TABLE legacy_assets (
    firm uuid, tender uuid, run_id text, path text, body bytea NOT NULL,
    digest bytea GENERATED ALWAYS AS (sha256(body)) STORED,
    PRIMARY KEY (firm, tender, run_id, path), FOREIGN KEY (firm, tender, run_id) REFERENCES legacy_runs
);
ALTER TABLE legacy_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE legacy_assets ENABLE ROW LEVEL SECURITY;

-- One row per in-flight or unsuccessful attempt. Source and target are digests
-- scoped to the identity project, request type, address and (for target) email.
CREATE TABLE attempts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), source text NOT NULL, target text, expires timestamptz NOT NULL
);
CREATE INDEX ON attempts (source);
CREATE INDEX ON attempts (expires);
ALTER TABLE attempts ENABLE ROW LEVEL SECURITY;

CREATE FUNCTION reserve_attempt(origin text, recipient text, per_source int, per_target int, lifetime int)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE ticket uuid; stamp timestamptz;
BEGIN
    -- Serialize only the reservation for this source. Commit before calling Google.
    PERFORM pg_advisory_xact_lock(hashtextextended(origin, 0));
    stamp := clock_timestamp();
    DELETE FROM attempts WHERE expires <= stamp;
    IF (SELECT count(*) >= per_source OR count(*) FILTER (WHERE target = recipient) >= per_target
        FROM attempts WHERE source = origin) THEN RETURN NULL; END IF;
    INSERT INTO attempts (source, target, expires)
        VALUES (origin, recipient, stamp + lifetime * interval '1 second') RETURNING id INTO ticket;
    RETURN ticket;
END $$;
CREATE FUNCTION release_attempt(origin text, ticket uuid, success boolean)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE recipient text;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(origin, 0));
    DELETE FROM attempts WHERE id = ticket AND source = origin RETURNING target INTO recipient;
    -- Past mistakes still count against the address after a correct password.
    IF success THEN
        UPDATE attempts SET target = NULL WHERE source = origin AND target = recipient;
    END IF;
END $$;

-- The app never gets direct access to the identity tables. The server verifies the
-- Google account first. Consume the invitation and open the session in one transaction.
CREATE FUNCTION start_login(project text, subject text, address text, valid_since bigint,
                            invitation text, token text, ttl int)
RETURNS TABLE (person_id uuid, session_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE account uuid; invited_to uuid;
BEGIN
    SELECT id INTO account FROM people WHERE issuer = project AND uid = subject FOR UPDATE;
    IF NOT FOUND THEN RETURN; END IF;
    IF invitation IS NOT NULL THEN
        DELETE FROM invitations WHERE digest = invitation AND person = account AND expires > clock_timestamp()
            RETURNING firm INTO invited_to;
        IF NOT FOUND THEN RETURN; END IF;
        INSERT INTO memberships VALUES (invited_to, account, 'member') ON CONFLICT DO NOTHING;
    END IF;
    IF NOT EXISTS (SELECT FROM memberships WHERE person = account) THEN RETURN; END IF;
    DELETE FROM logins WHERE expires <= now();
    RETURN QUERY INSERT INTO logins (digest, person, email, since, checked, expires)
        VALUES (token, account, address, valid_since, floor(extract(epoch FROM now())), now() + ttl * interval '1 second')
        RETURNING person, id;
END $$;

CREATE FUNCTION session_info(token text, project text)
RETURNS TABLE (uid text, email text, since bigint, checked bigint, person uuid, session_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT p.uid, l.email, l.since, l.checked, p.id, l.id FROM logins l JOIN people p ON l.person = p.id
    WHERE l.digest = token AND l.expires > statement_timestamp() AND p.issuer = project
      AND EXISTS (SELECT FROM memberships m WHERE m.person = p.id)
$$;
CREATE FUNCTION confirm_login(token text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
    UPDATE logins SET checked = floor(extract(epoch FROM now())) WHERE digest = token
$$;
CREATE FUNCTION end_login(token text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
    DELETE FROM logins WHERE digest = token
$$;

-- Ending an assignment also invalidates old tabs, even if the person is later re-admitted.
CREATE FUNCTION revoke_sessions() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW IS NOT DISTINCT FROM OLD THEN RETURN OLD; END IF;
    IF TG_TABLE_NAME = 'memberships' THEN
        DELETE FROM operator_grants WHERE approved_by = OLD.person AND firm = OLD.firm;
    ELSIF EXISTS (SELECT FROM recovery_exclusions WHERE tender = OLD.tender) THEN
        RETURN OLD;    -- the tender itself is deleted, which signs nobody out
    END IF;
    DELETE FROM logins WHERE person = OLD.person;
    DELETE FROM invitations WHERE person = OLD.person AND firm = OLD.firm;
    RETURN OLD;
END $$;
CREATE TRIGGER membership_ended AFTER DELETE OR UPDATE ON memberships
    FOR EACH ROW EXECUTE FUNCTION revoke_sessions();
CREATE TRIGGER assignment_ended AFTER DELETE OR UPDATE ON assignments
    FOR EACH ROW EXECUTE FUNCTION revoke_sessions();

CREATE FUNCTION actor() RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT person FROM logins WHERE digest = current_setting('estim.session', true) AND expires > statement_timestamp()
$$;

-- An admin can admit and remove members, but only a tender assignment permits reading.
CREATE FUNCTION invite(target uuid, project text, subject text, token text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE account uuid;
BEGIN
    PERFORM FROM memberships WHERE firm = target AND person = actor() AND role = 'admin' FOR SHARE;
    IF NOT FOUND THEN RETURN false; END IF;
    INSERT INTO people (issuer, uid) VALUES (project, subject) ON CONFLICT DO NOTHING;
    SELECT id INTO account FROM people WHERE issuer = project AND uid = subject FOR UPDATE;
    IF EXISTS (SELECT FROM memberships WHERE firm = target AND person = account) THEN RETURN false; END IF;
    INSERT INTO invitations VALUES (token, target, account, clock_timestamp() + interval '24 hours')
        ON CONFLICT (firm, person) DO UPDATE SET digest = excluded.digest, expires = excluded.expires;
    RETURN true;
END $$;
CREATE FUNCTION revoke_member(target uuid, project text, subject text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE account uuid;
BEGIN
    PERFORM FROM memberships WHERE firm = target AND person = actor() AND role = 'admin' FOR SHARE;
    IF NOT FOUND THEN RETURN false; END IF;
    SELECT id INTO account FROM people WHERE issuer = project AND uid = subject FOR UPDATE;
    DELETE FROM invitations WHERE firm = target AND person = account;
    DELETE FROM memberships WHERE firm = target AND person = account AND role = 'member';
    RETURN true;
END $$;

-- Only an existing tender owner can delegate access, and only to a current member.
CREATE FUNCTION assign(target uuid, project text, subject text, permission text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE company uuid; account uuid;
BEGIN
    SELECT firm INTO company FROM assignments
        WHERE tender = target AND person = actor() AND role = 'owner' FOR SHARE;
    IF NOT FOUND THEN RETURN false; END IF;
    SELECT m.person INTO account FROM memberships m JOIN people p ON p.id = m.person
        WHERE m.firm = company AND p.issuer = project AND p.uid = subject FOR SHARE OF m;
    IF NOT FOUND THEN RETURN false; END IF;
    IF permission IS NULL THEN
        DELETE FROM assignments WHERE tender = target AND person = account AND role <> 'owner';
    ELSIF permission IN ('viewer', 'editor') THEN
        INSERT INTO assignments VALUES (company, target, account, permission)
            ON CONFLICT (firm, tender, person) DO UPDATE SET role = excluded.role
            WHERE assignments.role <> 'owner';
    ELSE
        RETURN false;
    END IF;
    RETURN FOUND;
END $$;

ALTER TABLE firms ENABLE ROW LEVEL SECURITY;
ALTER TABLE people ENABLE ROW LEVEL SECURITY;
ALTER TABLE invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE logins ENABLE ROW LEVEL SECURITY;
ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenders ENABLE ROW LEVEL SECURITY;
ALTER TABLE changes ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_memberships ON memberships FOR SELECT USING (person = (SELECT actor()));
CREATE POLICY own_firms ON firms FOR SELECT USING (id IN (SELECT firm FROM memberships));
CREATE POLICY own_assignments ON assignments FOR SELECT USING (
    person = (SELECT actor()) AND firm IN (SELECT firm FROM memberships)
);
CREATE POLICY assigned ON tenders FOR SELECT USING (
    (firm, id) IN (SELECT firm, tender FROM assignments)
);
CREATE POLICY pinned_import ON legacy_runs FOR SELECT USING (
    (firm, tender, run_id) IN (SELECT firm, id, run_id FROM tenders WHERE imported)
);
CREATE POLICY published_asset ON legacy_assets FOR SELECT USING (
    (firm, tender, run_id) IN (SELECT firm, tender, run_id FROM legacy_runs)
);
CREATE POLICY read_changes ON changes FOR SELECT USING (
    (firm, tender) IN (SELECT firm, tender FROM assignments)
);
CREATE POLICY edit ON changes FOR INSERT WITH CHECK (
    author = (SELECT actor()) AND (firm, tender) IN (
        SELECT firm, tender FROM assignments WHERE role IN ('editor', 'owner')
    ) AND (firm, tender, run_id) IN (SELECT firm, id, run_id FROM tenders)
);

-- The bid status set on a tender; the newest row stands. A tender with none is new until its reading has a result and
-- calculating after. New and calculating take nothing more. The others may take an amount in kronor and a day, which
-- the app carries over when a bid is lost or declined, and only a lost or declined one takes a reason.
CREATE TABLE bid_status (
    seq bigint GENERATED ALWAYS AS IDENTITY, firm uuid, tender uuid, status text NOT NULL,
    amount bigint CHECK (amount BETWEEN 0 AND 999999999999), day date, reason text,
    note text CHECK (char_length(note) BETWEEN 1 AND 2000),
    author uuid NOT NULL REFERENCES people, at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (CASE status
        WHEN 'new' THEN num_nonnulls(amount, day, reason, note) = 0
        WHEN 'calculating' THEN num_nonnulls(amount, day, reason, note) = 0
        WHEN 'submitted' THEN reason IS NULL
        WHEN 'won' THEN reason IS NULL
        WHEN 'lost' THEN coalesce(reason IN ('price', 'time', 'solution', 'relation', 'unknown'), true)
        WHEN 'declined' THEN coalesce(reason IN ('capacity', 'kind', 'deadline', 'terms'), true)
        ELSE false END),
    PRIMARY KEY (firm, tender, seq),
    FOREIGN KEY (firm, tender) REFERENCES tenders (firm, id) ON DELETE RESTRICT
);
ALTER TABLE bid_status ENABLE ROW LEVEL SECURITY;
CREATE POLICY read_bid ON bid_status FOR SELECT USING ((firm, tender) IN (SELECT firm, tender FROM assignments));
CREATE POLICY set_bid ON bid_status FOR INSERT WITH CHECK (
    author = (SELECT actor()) AND (firm, tender) IN (
        SELECT firm, tender FROM assignments WHERE role IN ('editor', 'owner')
    )
);

-- A bucket suffix and the right to create a tender are provisioned separately from membership.
CREATE TABLE firm_buckets (
    firm uuid PRIMARY KEY REFERENCES firms, suffix text UNIQUE NOT NULL CHECK (suffix ~ '^[0-9a-f]{20}$'),
    UNIQUE (firm, suffix)
);
CREATE TABLE tender_creators (
    firm uuid, person uuid, PRIMARY KEY (firm, person),
    FOREIGN KEY (firm, person) REFERENCES memberships ON DELETE CASCADE
);
CREATE TABLE reading_grants (
    firm uuid, person uuid, PRIMARY KEY (firm, person),
    FOREIGN KEY (firm, person) REFERENCES memberships ON DELETE CASCADE
);
-- A new tender has one upload. Reusing the request ID recovers a lost creation response.
CREATE TABLE uploads (
    firm uuid NOT NULL, tender uuid PRIMARY KEY, person uuid NOT NULL REFERENCES people,
    request uuid NOT NULL, suffix text NOT NULL,
    expires timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '24 hours'),
    state text NOT NULL DEFAULT 'open' CHECK (state IN ('open','pending_verification','sealed','cancelled')),
    UNIQUE (firm, person, request), UNIQUE (firm, tender), UNIQUE (firm, tender, person, suffix),
    FOREIGN KEY (firm, suffix) REFERENCES firm_buckets (firm, suffix),
    FOREIGN KEY (firm, tender) REFERENCES tenders (firm, id)
);
CREATE TABLE file_versions (
    firm uuid NOT NULL, tender uuid NOT NULL, id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    path text NOT NULL, size bigint NOT NULL CHECK (size > 0),
    sha256 text CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    digests text[] NOT NULL CHECK (cardinality(digests) = (size + 4194303) / 4194304),
    generations bigint[] NOT NULL DEFAULT '{}', CHECK (cardinality(generations) <= cardinality(digests)),
    UNIQUE (firm, tender, path), FOREIGN KEY (firm, tender) REFERENCES uploads (firm, tender)
);
ALTER TABLE firm_buckets ENABLE ROW LEVEL SECURITY;
ALTER TABLE tender_creators ENABLE ROW LEVEL SECURITY;
ALTER TABLE reading_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE uploads ENABLE ROW LEVEL SECURITY;
ALTER TABLE file_versions ENABLE ROW LEVEL SECURITY;
CREATE POLICY creator ON tender_creators FOR SELECT USING (person = (SELECT actor()));
CREATE POLICY provisioned ON firm_buckets FOR SELECT USING (firm IN (SELECT firm FROM tender_creators));
CREATE POLICY visible_upload ON uploads FOR SELECT USING (
    (firm, tender) IN (SELECT firm, tender FROM assignments WHERE
        state = 'sealed' OR (uploads.person = (SELECT actor()) AND role = 'owner'))
);
CREATE POLICY visible_version ON file_versions FOR SELECT USING (
    (firm, tender) IN (SELECT firm, tender FROM uploads)
);
-- The runtime cannot change any column directly. Sealing freezes the ordered object generations.
CREATE VIEW manifests WITH (security_invoker = true) AS
    SELECT firm, tender, person, suffix, id AS version, path, size, sha256, digests, generations
    FROM uploads JOIN file_versions USING (firm, tender) WHERE state = 'sealed';

CREATE FUNCTION open_upload(company uuid, ticket uuid, title text, files jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE account uuid := actor(); bucket text; target uuid;
BEGIN
    SELECT b.suffix INTO bucket FROM firm_buckets b JOIN tender_creators c USING (firm)
        JOIN memberships m USING (firm, person) WHERE firm = company AND person = account FOR SHARE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(ticket::text, 1));
    SELECT tender INTO target FROM uploads WHERE firm = company AND person = account AND request = ticket;
    IF FOUND THEN RETURN target; END IF;
    INSERT INTO tenders (firm, name, managed) VALUES (company, title, true) RETURNING id INTO target;
    INSERT INTO assignments VALUES (company, target, account, 'owner');
    INSERT INTO uploads (firm, tender, person, request, suffix) VALUES (company, target, account, ticket, bucket);
    INSERT INTO file_versions (firm, tender, path, size, digests)
        SELECT company, target, f.path, f.size, f.digests
        FROM jsonb_to_recordset(files) AS f(path text, size bigint, digests text[]);
    RETURN target;
END $$;

-- A submission owns exactly one logical run. Only the scheduler login may claim work,
-- and only in firms explicitly provisioned for that login. Readers get no SQL access.
CREATE TABLE worker_firms (
    login name, firm uuid REFERENCES firms, PRIMARY KEY (login, firm)
);
CREATE TABLE jobs (
    firm uuid NOT NULL, tender uuid NOT NULL, id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    submitted timestamptz NOT NULL DEFAULT clock_timestamp(),
    sealed timestamptz, requeued timestamptz, progress timestamptz, first_source timestamptz, finished timestamptz,
    refusal text CHECK (refusal IN ('paused','day','month','experiment','busy')),
    person uuid NOT NULL, suffix text NOT NULL,
    inputs jsonb NOT NULL, verified jsonb NOT NULL DEFAULT '{}',
    verified_bytes bigint NOT NULL DEFAULT 0, steps integer NOT NULL DEFAULT 0, dispatching boolean NOT NULL DEFAULT false,
    state text NOT NULL DEFAULT 'pending_verification'
        CHECK (state IN ('pending_verification','queued','reading','stopped','completed')),
    reason text, attempt uuid, worker name, lease_until timestamptz,
    verified_files integer NOT NULL DEFAULT 0, files jsonb, preview jsonb, failure jsonb, draft jsonb,
    checked_groups jsonb NOT NULL DEFAULT '{}',
    recovered boolean NOT NULL DEFAULT false,
    -- Private from submission, including jobs that never dispatch. No runtime SELECT grant.
    trace_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    -- The named step the reading has reached once its files are read, as the worker last reported it.
    step text CHECK (step IN ('facts','build','link')),
    -- How many answers beyond two each step may ask for, one per continue after our check refused them all. Last, as
    -- resume_job.sql's ADD COLUMN puts it on an existing database.
    extra jsonb NOT NULL DEFAULT '{}',
    CHECK (NOT recovered OR (state IN ('completed','stopped') AND worker IS NULL AND lease_until IS NULL
                             AND NOT dispatching AND reason IS DISTINCT FROM 'reconciliation')),
    UNIQUE (firm, id), UNIQUE (firm, tender),
    FOREIGN KEY (firm, tender, person, suffix) REFERENCES uploads (firm, tender, person, suffix)
);
CREATE INDEX ON jobs (firm, submitted) WHERE state NOT IN ('completed','stopped');
CREATE TABLE job_attempts (
    firm uuid, job uuid, id uuid, worker name NOT NULL, phase text NOT NULL,
    queued timestamptz NOT NULL, started timestamptz NOT NULL DEFAULT clock_timestamp(),
    heartbeat timestamptz, ended timestamptz, outcome text,
    PRIMARY KEY (firm, job, id),
    FOREIGN KEY (firm, job) REFERENCES jobs (firm, id)
);
-- Page images belong to one checked snapshot's attempt. PDF cuts are worker-only
-- inputs for replay. Re-cutting the same pages can produce different bytes.
CREATE TABLE reading_pages (
    firm uuid, job uuid, attempt uuid, path text, image bytea NOT NULL,
    digest bytea GENERATED ALWAYS AS (sha256(image)) STORED,
    PRIMARY KEY (firm, job, attempt, path),
    FOREIGN KEY (firm, job, attempt) REFERENCES job_attempts (firm, job, id)
);
CREATE TABLE reading_cuts (
    firm uuid, job uuid, path text, pdf bytea NOT NULL,
    PRIMARY KEY (firm, job, path), FOREIGN KEY (firm, job) REFERENCES jobs (firm, id)
);
CREATE TABLE provider_steps (
    firm uuid, job uuid, step text, request_key uuid UNIQUE NOT NULL,
    fingerprint bytea NOT NULL, attempt uuid NOT NULL, dispatched timestamptz NOT NULL DEFAULT clock_timestamp(),
    model text, reserved_usd numeric, settled timestamptz, late boolean NOT NULL DEFAULT false,
    input_tokens integer, output_tokens integer, trace_id uuid NOT NULL DEFAULT gen_random_uuid(),
    section text, receipt text, status integer, usd numeric, answer bytea, answer_sha256 bytea,
    -- The step's try, 0 to 7: a free 429, 500 or 503 lets the next try go out with its own reservation and receipt.
    -- resume_job moves eight refused tries below 0, so that the step gets 0 to 7 again.
    retry integer NOT NULL DEFAULT 0,
    retryable boolean GENERATED ALWAYS AS (retry < 7 AND NOT late AND settled IS NOT NULL AND
        receipt <> '' AND status IN (429,500,503) AND usd IS NOT DISTINCT FROM 0) STORED NOT NULL,
    PRIMARY KEY (firm, job, step, retry),
    CHECK ((receipt IS NULL) = (status IS NULL)),
    CHECK (reserved_usd IS NULL OR (reserved_usd >= 0 AND reserved_usd < 'Infinity')),
    CHECK (usd IS NULL OR (receipt IS NOT NULL AND usd >= 0 AND usd < 'Infinity')),
    CHECK (answer IS NULL OR (status = 200 AND usd IS NOT NULL)),
    FOREIGN KEY (firm, job, attempt) REFERENCES job_attempts (firm, job, id)
);
CREATE TABLE reading_results (
    firm uuid, job uuid, attempt uuid NOT NULL, bundle jsonb NOT NULL, report jsonb NOT NULL,
    ledger jsonb, sources jsonb NOT NULL, fingerprint bytea NOT NULL,
    PRIMARY KEY (firm, job), FOREIGN KEY (firm, job, attempt) REFERENCES job_attempts (firm, job, id)
);
-- Append-only decisions. The last event alone can approve a revision. A correction supersedes it.
CREATE TABLE review_events (
    firm uuid, job uuid, seq integer CHECK (seq > 0),
    author uuid NOT NULL REFERENCES people, who text NOT NULL, at timestamptz NOT NULL DEFAULT clock_timestamp(),
    revision text NOT NULL, nr text, before numeric, quantity numeric,
    CHECK ((nr IS NULL AND before IS NULL AND quantity IS NULL) OR
           (nr IS NOT NULL AND quantity IS NOT NULL AND quantity > 0 AND quantity <= 1000000000)),
    PRIMARY KEY (firm, job, seq), FOREIGN KEY (firm, job) REFERENCES reading_results (firm, job)
);
ALTER TABLE review_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE worker_firms ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE provider_steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE reading_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE reading_pages ENABLE ROW LEVEL SECURITY;
ALTER TABLE reading_cuts ENABLE ROW LEVEL SECURITY;
CREATE POLICY cited ON reading_pages FOR SELECT USING (EXISTS (
    SELECT FROM jobs j WHERE j.firm = reading_pages.firm AND j.id = reading_pages.job
        AND (j.preview->>'attempt' = reading_pages.attempt::text OR EXISTS (
            SELECT FROM reading_results r WHERE (r.firm, r.job, r.attempt) =
                (reading_pages.firm, reading_pages.job, reading_pages.attempt)
                AND r.sources->'pages' ? reading_pages.path
        ))
));
CREATE POLICY visible_job ON jobs FOR SELECT USING ((firm, tender) IN (SELECT firm, tender FROM uploads));

CREATE POLICY visible_attempt ON job_attempts FOR SELECT USING (
    (firm, job) IN (SELECT firm, id FROM jobs)
);
CREATE POLICY completed ON reading_results FOR SELECT USING (
    (firm, job, attempt) IN (SELECT firm, id, attempt FROM jobs WHERE state = 'completed')
);
CREATE POLICY review_history ON review_events FOR SELECT USING (
    (firm, job) IN (SELECT firm, job FROM reading_results)
);
CREATE POLICY record_review ON review_events FOR INSERT WITH CHECK (
    author = (SELECT actor()) AND (firm, job) IN (
        SELECT j.firm, j.id FROM jobs j JOIN assignments a USING (firm, tender)
        WHERE j.state = 'completed' AND (a.role = 'owner' OR (a.role = 'editor' AND nr IS NOT NULL))
    )
);

CREATE VIEW job_status WITH (security_invoker = true) AS
    SELECT j.id, j.tender, j.submitted, j.verified_bytes, j.verified_files, j.steps,
        j.files, j.preview, j.failure, j.draft,
        j.sealed, j.progress, j.first_source, j.finished, j.refusal,
        coalesce(j.lease_until <= statement_timestamp(), false) AS expired,
        CASE WHEN j.lease_until > statement_timestamp() THEN NULL
             WHEN j.state = 'queued' OR (j.state = 'reading' AND NOT j.dispatching) OR
                  (j.state = 'pending_verification' AND u.expires > statement_timestamp())
             THEN coalesce(j.lease_until,j.requeued,j.sealed,j.submitted) END AS waiting_since,
        u.person = actor() AS own,
        (SELECT sum(size) FROM file_versions WHERE tender = j.tender) AS total_bytes,
        (SELECT count(*) FROM file_versions WHERE tender = j.tender) AS total_files,
        CASE WHEN j.state = 'reading' AND j.dispatching AND j.lease_until <= statement_timestamp() THEN 'stopped'
             WHEN j.state = 'pending_verification' AND u.expires <= statement_timestamp() THEN 'stopped'
             WHEN j.state = 'reading' AND j.lease_until <= statement_timestamp() THEN 'queued'
             ELSE j.state END AS state,
        CASE WHEN j.state = 'pending_verification' AND u.expires <= statement_timestamp() THEN 'expired'
             WHEN j.state = 'reading' AND j.dispatching AND j.lease_until <= statement_timestamp()
             THEN 'reconciliation' ELSE j.reason END AS reason,
        coalesce(j.lease_until > statement_timestamp() AND
            (j.state = 'reading' OR (j.state = 'pending_verification' AND u.expires > statement_timestamp())),
            false) AS running,
        j.step
    FROM jobs j JOIN uploads u USING (firm, tender);

-- Close a ticket once. A later receipt, stop or replacement must not rewrite its history.
CREATE FUNCTION close_attempt() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    UPDATE job_attempts SET ended = least(OLD.lease_until, clock_timestamp()),
        outcome = CASE WHEN OLD.lease_until <= clock_timestamp() THEN 'expired'
                       WHEN NEW.state = 'queued' THEN 'sealed' ELSE NEW.state END
        WHERE firm = OLD.firm AND job = OLD.id AND id = OLD.attempt AND ended IS NULL;
    RETURN NEW;
END $$;
CREATE TRIGGER close_ticket AFTER UPDATE ON jobs FOR EACH ROW
    WHEN (OLD.lease_until IS NOT NULL AND (NEW.lease_until IS NULL OR NEW.attempt <> OLD.attempt))
    EXECUTE FUNCTION close_attempt();

-- Freeze every input, including storage generations. The hashes of whole files are
-- worker checkpoints, never supplied by the app.
CREATE FUNCTION upload_inputs(target uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT jsonb_agg(to_jsonb(v) - 'sha256' ORDER BY path COLLATE "C")
    FROM file_versions v WHERE tender = target
$$;

-- Rights first, then the upload, then the job. A revocation already holds
-- the affected grant when its trigger stops work. Never take these locks in reverse.
CREATE FUNCTION owned_upload(target uuid, operation text) RETURNS uploads
LANGUAGE plpgsql SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item uploads;
BEGIN
    PERFORM FROM memberships m JOIN assignments a USING (firm, person) JOIN logins l USING (person)
        WHERE a.tender = target AND a.role = 'owner' AND l.digest = current_setting('estim.session', true)
        AND l.expires > clock_timestamp()
        AND (operation = 'cancelled' OR EXISTS (
            SELECT FROM tender_creators WHERE firm = m.firm AND person = m.person FOR SHARE))
        AND (operation <> 'submit' OR EXISTS (
            SELECT FROM reading_grants WHERE firm = m.firm AND person = m.person FOR SHARE))
        FOR SHARE OF m,l FOR UPDATE OF a;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    SELECT * INTO item FROM uploads WHERE tender = target AND person = actor() FOR UPDATE;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    RETURN item;
END $$;

CREATE FUNCTION submit_job(target uuid, versions uuid[]) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item uploads := owned_upload(target, 'submit'); run uuid;
BEGIN
    IF item.state = 'cancelled' OR
        (item.state <> 'sealed' AND item.expires <= clock_timestamp()) THEN RETURN NULL; END IF;
    IF versions IS NULL OR cardinality(versions) = 0 OR versions IS DISTINCT FROM (
        SELECT array_agg(id ORDER BY path COLLATE "C") FROM file_versions WHERE tender = target
    ) OR EXISTS (SELECT FROM file_versions WHERE tender = target AND cardinality(digests) <> cardinality(generations))
        THEN RAISE EXCEPTION 'incomplete upload' USING ERRCODE = 'P0001'; END IF;
    IF item.state = 'open' THEN
        UPDATE uploads SET state = 'pending_verification' WHERE tender = target;
        INSERT INTO jobs (firm, tender, person, suffix, inputs)
            VALUES (item.firm, target, item.person, item.suffix, upload_inputs(target)) RETURNING id INTO run;
    ELSE
        SELECT id INTO run FROM jobs WHERE tender = target AND inputs = upload_inputs(target);
        IF NOT FOUND THEN RAISE EXCEPTION 'changed upload'; END IF;
    END IF;
    RETURN run;
END $$;

CREATE FUNCTION stop_job(target uuid, why text) RETURNS void
LANGUAGE plpgsql SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    UPDATE uploads SET state = 'cancelled' WHERE tender = target AND state = 'pending_verification';
    UPDATE jobs SET state = 'stopped', reason = why, lease_until = NULL,
        finished = coalesce(finished,clock_timestamp()),
        failure = CASE WHEN why IN ('cancelled','revoked') THEN NULL
            WHEN why IN ('provider_refused','provider_blocked','invalid_provider_answer','reconciliation')
            THEN (SELECT jsonb_build_object('step', split_part(p.step, ':', 1), 'section', p.section, 'reason', why)
                  FROM provider_steps p WHERE p.job = jobs.id AND p.answer IS NULL AND NOT p.retryable
                  ORDER BY (p.usd IS NULL OR p.status = 200) DESC, (p.status = 422) DESC,
                           (p.usd > 0) DESC, p.dispatched LIMIT 1)
            ELSE failure END
        WHERE tender = target AND (state NOT IN ('completed','stopped') OR reason = 'reconciliation');
END $$;

CREATE FUNCTION cancel_job(target uuid, run text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE current_state text;
BEGIN
    PERFORM owned_upload(target, 'cancelled');
    SELECT state INTO current_state FROM jobs WHERE tender = target AND id::text = run FOR UPDATE;
    IF NOT FOUND OR current_state = 'completed' THEN RETURN false; END IF;
    PERFORM stop_job(target, 'cancelled');
    RETURN true;
END $$;

-- Whether resume_job takes the job, for the button and for the click. A step with no answer may be asked again only if
-- each of its tries was refused for free. A file that cannot be used, or an answer cut off at the output limit,
-- would stop the reading again.
CREATE FUNCTION resumable(run uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT EXISTS (SELECT FROM jobs j JOIN uploads u USING (firm, tender) WHERE j.id = run AND u.person = actor()
        AND j.state = 'stopped' AND NOT j.recovered AND u.state = 'sealed'
        AND j.reason IN ('reader_failed','attempts_exhausted','provider_refused')
        AND coalesce(j.failure->>'reason','') NOT IN ('unsupported','too-large','input-unavailable','cut')
        AND NOT EXISTS (SELECT FROM provider_steps p WHERE p.job = run AND p.answer IS NULL AND
            (NOT p.late AND p.receipt <> '' AND p.status IN (429,500,503) AND p.usd = 0) IS NOT TRUE))
$$;

-- Put a stopped reading back in the queue under its own job, so that its reader replays every answer it holds.
CREATE FUNCTION resume_job(target uuid, run text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item jobs;
BEGIN
    PERFORM owned_upload(target, 'submit');
    SELECT * INTO item FROM jobs WHERE tender = target AND id::text = run FOR UPDATE;
    IF NOT FOUND OR NOT resumable(item.id) THEN RETURN false; END IF;
    -- Eight free refusals move below the step's lowest try and keep their receipts. dispatch_for then gives try 0.
    UPDATE provider_steps p SET retry = p.retry - 8 + used.lowest
        FROM (SELECT step, min(retry) AS lowest FROM provider_steps WHERE job = item.id
              GROUP BY step HAVING bool_or(retry = 7 AND answer IS NULL)) used
        WHERE p.job = item.id AND p.step = used.step AND p.retry >= 0;
    IF provider_failure(item.id) IS NOT NULL THEN RAISE EXCEPTION 'unresolved provider step'; END IF;
    UPDATE jobs SET state = 'queued', reason = NULL, failure = NULL, refusal = NULL, finished = NULL,
        requeued = clock_timestamp(), progress = clock_timestamp(),
        extra = CASE WHEN failure->>'reason' = 'incomplete' THEN extra || jsonb_build_object(
            failure->>'step', coalesce((extra->>(failure->>'step'))::int, 0) + 1) ELSE extra END
        WHERE id = item.id;
    RETURN true;
END $$;

-- Delete a tender for its owner, unless it is being read, and give the place of each original in the firm's bucket. The
-- caller deletes those objects and only then commits, so a listed tender may lack files but no file outlives its tender.
-- recovery_exclusions keeps the firm, the ID and the time, so that no restore brings the tender back.
CREATE FUNCTION delete_tender(target uuid) RETURNS TABLE (suffix text, version uuid, parts integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE company uuid; run uuid;
BEGIN
    -- An upload holds this lock shared while it stores a part (api/uploads.py, transfer).
    PERFORM pg_advisory_xact_lock(hashtextextended(target::text, 2));
    SELECT a.firm INTO company FROM memberships m JOIN assignments a USING (firm, person) JOIN logins l USING (person)
        WHERE a.tender = target AND a.role = 'owner' AND l.digest = current_setting('estim.session', true)
        AND l.expires > clock_timestamp() FOR SHARE OF m,l FOR UPDATE OF a;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    PERFORM FROM uploads WHERE tender = target FOR UPDATE;
    SELECT id INTO run FROM jobs WHERE tender = target FOR UPDATE;
    IF EXISTS (SELECT FROM job_status WHERE tender = target AND state NOT IN ('completed','stopped'))
        THEN RAISE object_in_use; END IF;
    RETURN QUERY SELECT u.suffix, v.id, cardinality(v.digests) FROM uploads u JOIN file_versions v USING (firm, tender)
        WHERE u.tender = target;
    INSERT INTO recovery_exclusions (firm, tender) VALUES (company, target) ON CONFLICT DO NOTHING;
    DELETE FROM part_grants WHERE (firm, job) = (company, run);
    DELETE FROM call_grants WHERE (firm, job) = (company, run);
    DELETE FROM review_events WHERE (firm, job) = (company, run);
    DELETE FROM reading_results WHERE (firm, job) = (company, run);
    DELETE FROM provider_steps WHERE (firm, job) = (company, run);
    DELETE FROM reading_cuts WHERE (firm, job) = (company, run);
    DELETE FROM reading_pages WHERE (firm, job) = (company, run);
    DELETE FROM job_attempts WHERE (firm, job) = (company, run);
    DELETE FROM jobs WHERE (firm, tender) = (company, target);
    DELETE FROM file_versions WHERE (firm, tender) = (company, target);
    DELETE FROM uploads WHERE (firm, tender) = (company, target);
    DELETE FROM changes WHERE (firm, tender) = (company, target);
    DELETE FROM bid_status WHERE (firm, tender) = (company, target);
    DELETE FROM operator_audit WHERE (firm, tender) = (company, target);
    DELETE FROM assignments WHERE (firm, tender) = (company, target);
    DELETE FROM tenders WHERE (firm, id) = (company, target);
END $$;

-- Reassignment must never resurrect the old owner's submission, even after sealing.
CREATE FUNCTION cancel_open_uploads() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE target uuid;
BEGIN
    IF TG_OP = 'UPDATE' AND NEW IS NOT DISTINCT FROM OLD THEN RETURN OLD; END IF;
    IF TG_TABLE_NAME = 'assignments' THEN target := OLD.tender; END IF;
    IF TG_TABLE_NAME <> 'reading_grants' THEN
        UPDATE uploads SET state = 'cancelled' WHERE firm = OLD.firm AND person = OLD.person
            AND (target IS NULL OR tender = target) AND state = 'open';
    END IF;
    IF TG_TABLE_NAME = 'tender_creators' THEN RETURN OLD; END IF;
    FOR target IN SELECT tender FROM uploads WHERE firm = OLD.firm AND person = OLD.person
        AND (target IS NULL OR tender = target) AND state IN ('pending_verification','sealed') FOR UPDATE LOOP
        PERFORM stop_job(target, 'revoked');
    END LOOP;
    RETURN OLD;
END $$;
CREATE TRIGGER cancel_on_unassign AFTER DELETE OR UPDATE ON assignments
    FOR EACH ROW EXECUTE FUNCTION cancel_open_uploads();
CREATE TRIGGER cancel_on_creator_removal AFTER DELETE OR UPDATE ON tender_creators
    FOR EACH ROW EXECUTE FUNCTION cancel_open_uploads();
CREATE TRIGGER cancel_on_reading_removal AFTER DELETE OR UPDATE ON reading_grants
    FOR EACH ROW EXECUTE FUNCTION cancel_open_uploads();

CREATE FUNCTION record_upload(target uuid, operation text, version uuid, part integer, generation bigint)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item uploads := owned_upload(target, operation);
BEGIN
    IF item.state <> 'sealed' AND item.expires <= clock_timestamp() THEN RETURN NULL; END IF;
    IF operation = 'cancelled' AND item.state IN ('open','pending_verification') THEN
        UPDATE uploads SET state = 'cancelled' WHERE tender = target;
        PERFORM stop_job(target, 'cancelled');
        RETURN true;
    END IF;
    IF item.state = 'open' AND operation = 'accept' AND generation > 0 THEN
        UPDATE file_versions SET generations = array_append(generations, generation)
            WHERE tender = target AND id = version AND cardinality(generations) = part
              AND part < cardinality(digests);
        RETURN FOUND;
    END IF;
    RETURN false;
END $$;

-- No transaction spans object or model I/O. Lock current rights for the duration
-- of each decision. Never let a worker select its own input, lease length or owner.
CREATE VIEW job_rights AS
    SELECT m.firm, m.person, a.tender, w.login
    FROM memberships m JOIN reading_grants r USING (firm, person)
    JOIN assignments a USING (firm, person) JOIN worker_firms w USING (firm)
    WHERE a.role = 'owner'
    FOR SHARE OF m,r,a,w;

-- Its columns are named, not j.*, so that a column added to jobs on an existing database leaves its shape as a fresh
-- one has it. locked_attempt fills a row of it by position, with the same names.
CREATE VIEW authorized_jobs AS
    SELECT j.firm, j.tender, j.id, j.submitted, j.sealed, j.requeued, j.progress, j.first_source, j.finished, j.refusal,
        j.person, j.suffix, j.inputs, j.verified, j.verified_bytes, j.steps, j.dispatching, j.state, j.reason,
        j.attempt, j.worker, j.lease_until, j.verified_files, j.files, j.preview, j.failure, j.draft,
        j.checked_groups, j.recovered, j.trace_id, u.expires, u.state AS upload_state
    FROM job_rights JOIN uploads u USING (firm, tender, person) JOIN jobs j USING (firm, tender, person, suffix)
    WHERE login = session_user;

-- A replacement grant cannot revive a previous worker's ticket.
CREATE FUNCTION withdraw_worker() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    UPDATE jobs SET worker = NULL, lease_until = CASE WHEN lease_until IS NOT NULL THEN clock_timestamp() END
        WHERE firm = OLD.firm AND worker = OLD.login AND (lease_until IS NOT NULL OR reason = 'reconciliation');
    RETURN OLD;
END $$;
CREATE TRIGGER worker_removed AFTER DELETE OR UPDATE ON worker_firms
    FOR EACH ROW EXECUTE FUNCTION withdraw_worker();

CREATE FUNCTION valid_input(item authorized_jobs) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT item.inputs = upload_inputs(item.tender) AND
        CASE WHEN item.state = 'pending_verification'
            THEN item.upload_state = 'pending_verification' AND item.expires > clock_timestamp()
            ELSE item.upload_state = 'sealed' AND NOT EXISTS (
                SELECT FROM file_versions WHERE tender = item.tender AND
                    (sha256 IS NULL OR sha256 IS DISTINCT FROM item.verified->>id::text))
        END
$$;

CREATE FUNCTION provider_failure(run uuid) RETURNS text
LANGUAGE sql STABLE SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT CASE WHEN bool_or(usd IS NULL OR status = 200) THEN 'reconciliation'
                WHEN bool_or(status = 422) THEN 'provider_blocked'
                WHEN bool_or(usd > 0) THEN 'invalid_provider_answer'
                WHEN count(*) > 0 THEN 'provider_refused' END
    FROM provider_steps WHERE job = run AND answer IS NULL AND NOT retryable
$$;

CREATE FUNCTION provider_complete(run uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT NOT EXISTS (SELECT FROM provider_steps WHERE job = run GROUP BY step
        HAVING count(answer) <> 1 OR bool_or(answer IS NULL AND NOT retryable))
$$;

CREATE FUNCTION stop_changed_reply(run uuid) RETURNS void
LANGUAGE sql SET search_path = pg_catalog, estim, pg_temp AS $$
    UPDATE jobs SET failure = '{"reason":"record"}' WHERE id = run;
    SELECT stop_job(tender, coalesce(provider_failure(run), 'reader_failed')) FROM jobs WHERE id = run
$$;

CREATE FUNCTION claim_job(can_read boolean)
RETURNS TABLE (company uuid, run uuid, ticket uuid, target uuid, phase text, bucket text, files jsonb, hashes jsonb)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item authorized_jobs;
BEGIN
    FOR item IN SELECT * FROM authorized_jobs
        WHERE (state = 'pending_verification' OR (can_read AND state IN ('queued','reading')))
        AND (lease_until IS NULL OR lease_until <= clock_timestamp())
        ORDER BY submitted FOR UPDATE SKIP LOCKED LOOP
        phase := CASE WHEN item.state = 'pending_verification' THEN item.state ELSE 'reading' END;
        IF item.state = 'pending_verification' AND item.expires <= clock_timestamp() THEN
            PERFORM stop_job(item.tender, 'expired');
        ELSIF valid_input(item) IS NOT TRUE THEN
            PERFORM stop_job(item.tender, 'invalid_input');
        ELSIF provider_failure(item.id) IS NOT NULL THEN
            PERFORM stop_job(item.tender, provider_failure(item.id));
        -- Check every saved reply before a parallel sibling can reserve on a replacement ticket.
        ELSIF EXISTS (SELECT FROM provider_steps p WHERE p.firm = item.firm AND p.job = item.id
                      AND p.answer_sha256 IS DISTINCT FROM sha256(p.answer)) THEN
            PERFORM stop_changed_reply(item.id);
        -- Count committed tickets under the job lock, even if a worker died before reporting.
        -- Each phase gets its initial attempt and at most two replacements across all workers,
        -- and again each time the job is put back.
        ELSIF (SELECT count(*) FROM job_attempts a WHERE a.firm = item.firm AND a.job = item.id
                   AND a.phase = claim_job.phase AND a.started >= coalesce(item.requeued,'-infinity')) >= 3 THEN
            PERFORM stop_job(item.tender, 'attempts_exhausted');
        ELSE
            ticket := gen_random_uuid();
            INSERT INTO job_attempts (firm, job, id, worker, phase, queued)
                VALUES (item.firm, item.id, ticket, session_user, phase,
                        coalesce(item.lease_until,item.requeued,item.sealed,item.submitted));
            -- Retire previous page URLs immediately. Retain the checked groups and the exact images
            -- under the replacement ticket, even if it is cancelled before replay finishes.
            IF item.preview IS NOT NULL THEN
                UPDATE reading_pages SET attempt = ticket WHERE firm = item.firm AND job = item.id;
            END IF;
            UPDATE jobs SET attempt = ticket, worker = session_user, state = phase, failure = NULL, step = NULL,
                preview = preview || jsonb_build_object('attempt', ticket, 'version', gen_random_uuid()),
                lease_until = clock_timestamp() + interval '60 seconds' WHERE id = item.id;
            RETURN QUERY SELECT item.firm, item.id, ticket, item.tender, phase, item.suffix, item.inputs, item.verified;
            RETURN;
        END IF;
    END LOOP;
END $$;

CREATE FUNCTION locked_attempt(claimant name, company uuid, run uuid, ticket uuid)
RETURNS authorized_jobs LANGUAGE plpgsql SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item authorized_jobs; target uuid;
BEGIN
    -- Wait for any withdrawal without holding the job. Read the ticket again
    -- after locking the upload, since cancellation can finish while we wait.
    SELECT tender INTO target FROM job_rights JOIN jobs USING (firm, tender, person)
        WHERE login = claimant AND firm = company AND id = run AND attempt = ticket
        AND worker = claimant;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    PERFORM FROM uploads WHERE tender = target FOR UPDATE;
    SELECT j.firm, j.tender, j.id, j.submitted, j.sealed, j.requeued, j.progress, j.first_source, j.finished, j.refusal,
           j.person, j.suffix, j.inputs, j.verified, j.verified_bytes, j.steps, j.dispatching, j.state, j.reason,
           j.attempt, j.worker, j.lease_until, j.verified_files, j.files, j.preview, j.failure, j.draft,
           j.checked_groups, j.recovered, j.trace_id, u.expires, u.state
        INTO item FROM jobs j JOIN uploads u USING (firm, tender)
        WHERE j.firm = company AND j.id = run AND j.attempt = ticket AND j.worker = claimant
        FOR UPDATE OF j;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    RETURN item;
END $$;

CREATE FUNCTION claimed_job(claimant name, company uuid, run uuid, ticket uuid, phase text, check_input boolean)
RETURNS authorized_jobs LANGUAGE plpgsql SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item authorized_jobs := locked_attempt(claimant, company, run, ticket);
BEGIN
    IF item.state IS DISTINCT FROM phase THEN RAISE insufficient_privilege; END IF;
    IF check_input AND valid_input(item) IS NOT TRUE THEN RAISE EXCEPTION 'changed input'; END IF;
    IF NOT coalesce(item.lease_until > clock_timestamp(), false) THEN RAISE insufficient_privilege; END IF;
    RETURN item;
END $$;

CREATE FUNCTION live_job(company uuid, run uuid, ticket uuid, phase text, check_input boolean DEFAULT true)
RETURNS authorized_jobs LANGUAGE sql SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT claimed_job(session_user, company, run, ticket, phase, check_input)
$$;

CREATE FUNCTION renew_job(company uuid, run uuid, ticket uuid, phase text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    PERFORM live_job(company, run, ticket, phase);
    UPDATE job_attempts SET heartbeat = clock_timestamp() WHERE firm = company AND job = run AND id = ticket;
    UPDATE jobs SET lease_until = clock_timestamp() + interval '60 seconds'
        WHERE id = run AND lease_until > clock_timestamp();
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
END $$;

CREATE FUNCTION step_job(company uuid, run uuid, ticket uuid, named text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    PERFORM live_job(company, run, ticket, 'reading');
    UPDATE jobs SET step = named WHERE id = run AND lease_until > clock_timestamp();
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
END $$;

CREATE FUNCTION checkpoint_job(company uuid, run uuid, ticket uuid, inventory jsonb, snapshot jsonb,
                               paths text[], images bytea[]) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item authorized_jobs; idx text; part jsonb; ordered jsonb; processed integer; read jsonb;
BEGIN
    item := live_job(company, run, ticket, 'reading');
    IF snapshot IS NOT NULL THEN
        idx := snapshot->>'group';
        IF snapshot->>'attempt' IS DISTINCT FROM ticket::text OR snapshot->>'slug' IS DISTINCT FROM item.tender::text
            OR snapshot->>'run_id' IS DISTINCT FROM run::text OR idx IS NULL OR idx::int <= 0
            THEN RAISE insufficient_privilege; END IF;
        -- A consumer from before the step sends no pages by file; its groups add none.
        part := jsonb_build_object('processed', snapshot->'processed', 'rows', snapshot->'rows',
                                  'tallies', snapshot->'tallies')
            || CASE WHEN snapshot ? 'read' THEN jsonb_build_object('read', snapshot->'read') ELSE '{}' END;
        IF snapshot ? 'read' AND (jsonb_typeof(snapshot->'read') IS DISTINCT FROM 'object'
            OR (SELECT coalesce(sum(value::int), 0) FROM jsonb_each_text(snapshot->'read'))
                IS DISTINCT FROM (snapshot->>'processed')::int
            OR EXISTS (SELECT FROM jsonb_object_keys(snapshot->'read') name WHERE NOT EXISTS (
                SELECT FROM jsonb_array_elements(item.files) f WHERE f->>'name' = name)))
            THEN RAISE check_violation; END IF;
        IF item.preview IS NOT NULL AND (item.preview->'docs' IS DISTINCT FROM snapshot->'docs'
                OR item.preview->'total' IS DISTINCT FROM snapshot->'total')
            THEN RAISE check_violation; END IF;
        IF item.checked_groups ? idx THEN
            -- A group the consumer from before the step stored has no pages by file, and a replay keeps it so.
            IF item.checked_groups->idx IS DISTINCT FROM
                (CASE WHEN item.checked_groups->idx ? 'read' THEN part ELSE part - 'read' END)
                THEN RAISE check_violation; END IF;
            RETURN;
        END IF;
        item.checked_groups := item.checked_groups || jsonb_build_object(idx, part);
        SELECT sum((value->>'processed')::int), jsonb_agg(value ORDER BY key::int)
            INTO processed, ordered FROM jsonb_each(item.checked_groups);
        IF processed > (snapshot->>'total')::int THEN RAISE check_violation; END IF;
        SELECT jsonb_object_agg(name, pages) INTO read FROM (
            SELECT r.key AS name, sum(r.value::int) AS pages
            FROM jsonb_each(item.checked_groups) g, jsonb_each_text(g.value->'read') r GROUP BY r.key) t;
        snapshot := (snapshot - 'group') || jsonb_build_object('processed', processed, 'read', coalesce(read, '{}'),
            'rows', jsonb_path_query_array(ordered, '$[*].rows[*]'),
            'tallies', jsonb_path_query_array(ordered, '$[*].tallies[*]'));
        INSERT INTO reading_pages SELECT company, run, ticket, path, image FROM unnest(paths, images) AS p(path,image)
            ON CONFLICT DO NOTHING;
    END IF;
    UPDATE jobs SET files = coalesce(inventory, files), preview = coalesce(snapshot, preview),
        progress = CASE WHEN (inventory IS NOT NULL AND files IS NULL) OR
            processed > coalesce((preview->>'processed')::int,0) THEN clock_timestamp() ELSE progress END,
        first_source = CASE WHEN first_source IS NULL AND EXISTS (
            SELECT FROM jsonb_array_elements(snapshot->'rows' || coalesce(snapshot->'tallies','[]')) r,
                jsonb_array_elements(r->'refs') ref JOIN reading_pages p
                ON p.path = (ref->>'d') || '-' || (ref->>'p') || '.webp'
            WHERE (p.firm,p.job,p.attempt) = (company,run,ticket) AND octet_length(p.image)>0
        ) THEN clock_timestamp() ELSE first_source END,
        checked_groups = item.checked_groups WHERE id = run AND lease_until > clock_timestamp();
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
END $$;

CREATE FUNCTION job_cuts(company uuid, run uuid, ticket uuid) RETURNS SETOF reading_cuts
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    PERFORM live_job(company, run, ticket, 'reading');
    RETURN QUERY SELECT * FROM reading_cuts WHERE firm = company AND job = run;
END $$;
CREATE FUNCTION job_extra(company uuid, run uuid, ticket uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    PERFORM live_job(company, run, ticket, 'reading');
    RETURN (SELECT extra FROM jobs WHERE id = run);
END $$;
CREATE FUNCTION save_cut(company uuid, run uuid, ticket uuid, filename text, data bytea) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    PERFORM live_job(company, run, ticket, 'reading');
    INSERT INTO reading_cuts VALUES (company, run, filename, data) ON CONFLICT DO NOTHING;
END $$;

CREATE FUNCTION fail_job(company uuid, run uuid, ticket uuid, phase text, detail jsonb DEFAULT NULL) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item authorized_jobs;
BEGIN
    item := live_job(company, run, ticket, phase, false);
    UPDATE jobs SET failure = detail - 'refusal', refusal = detail->>'refusal' WHERE id = run;
    PERFORM stop_job(item.tender, coalesce(provider_failure(run),
        CASE WHEN phase = 'pending_verification' THEN 'invalid_input' ELSE 'reader_failed' END));
END $$;

CREATE FUNCTION verify_file(company uuid, run uuid, ticket uuid, version uuid, digest text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item authorized_jobs;
BEGIN
    item := live_job(company, run, ticket, 'pending_verification');
    IF digest IS NULL OR digest !~ '^[0-9a-f]{64}$' OR item.verified ? version::text OR
        NOT EXISTS (SELECT FROM file_versions WHERE tender = item.tender AND id = version)
        THEN RAISE insufficient_privilege; END IF;
    UPDATE jobs SET progress = clock_timestamp(), verified_files = verified_files + 1,
        verified = verified || jsonb_build_object(version::text, digest),
        verified_bytes = verified_bytes + (SELECT size FROM file_versions WHERE id = version) WHERE id = run;
END $$;

CREATE FUNCTION seal_job(company uuid, run uuid, ticket uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item authorized_jobs;
BEGIN
    item := live_job(company, run, ticket, 'pending_verification');
    IF EXISTS (SELECT FROM file_versions WHERE tender = item.tender AND item.verified->>id::text IS NULL)
        THEN RAISE insufficient_privilege; END IF;
    UPDATE file_versions SET sha256 = item.verified->>id::text WHERE tender = item.tender;
    UPDATE uploads SET state = 'sealed' WHERE tender = item.tender AND expires > clock_timestamp();
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    UPDATE jobs SET state = 'queued', sealed = clock_timestamp(), progress = clock_timestamp(), lease_until = NULL
        WHERE id = run AND lease_until > clock_timestamp();
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
END $$;

-- A committed dispatch without a receipt is a barrier, including after process death.
-- Only this attempt can settle it. A new attempt can replay an identical, settled step.
CREATE FUNCTION dispatch_for(claimant name, company uuid, run uuid, ticket uuid, label text, key uuid, hash bytea,
                             reserve boolean, part text, engine text DEFAULT NULL, hold numeric DEFAULT NULL)
RETURNS TABLE (request_key uuid, answer bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE prior provider_steps; again integer := 0;
BEGIN
    PERFORM claimed_job(claimant, company, run, ticket, 'reading', true);
    -- Other steps may still be in flight on this ticket. A failed response,
    -- a duplicate in flight or an unresolved older ticket bars another dispatch.
    IF EXISTS (SELECT FROM provider_steps p WHERE p.job = run AND p.answer IS NULL AND NOT p.retryable
               AND (p.attempt <> ticket OR p.status IS NOT NULL OR p.step = label))
        THEN RAISE EXCEPTION 'unresolved provider step'; END IF;
    -- A key names one try. A new key after a try that may be repeated is the step's next try.
    SELECT * INTO prior FROM provider_steps p WHERE p.job = run AND p.step = label AND p.request_key = key;
    IF NOT FOUND THEN
        SELECT * INTO prior FROM provider_steps WHERE job = run AND step = label ORDER BY retry DESC LIMIT 1;
        IF prior.retryable THEN
            IF prior.fingerprint IS DISTINCT FROM hash THEN RAISE EXCEPTION 'changed step'; END IF;
            again := prior.retry + 1;
            prior := NULL;
        END IF;
    END IF;
    IF prior.request_key IS NOT NULL THEN
        IF prior.fingerprint IS DISTINCT FROM hash OR prior.request_key <> key OR reserve
            THEN RAISE EXCEPTION 'changed step'; END IF;
        IF prior.answer_sha256 IS DISTINCT FROM sha256(prior.answer) THEN
            -- End the ticket under the job lock. Raising here would roll the stop back.
            PERFORM stop_changed_reply(run);
            RETURN;
        END IF;
        RETURN QUERY SELECT prior.request_key, prior.answer;
    ELSIF reserve THEN
        UPDATE jobs SET dispatching = true WHERE id = run AND lease_until > clock_timestamp();
        IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
        RETURN QUERY INSERT INTO provider_steps (firm, job, step, request_key, fingerprint, attempt, section,
                                           model, reserved_usd, retry)
            VALUES (company, run, label, key, hash, ticket, part, engine, hold, again)
            RETURNING provider_steps.request_key, provider_steps.answer;
    END IF;
END $$;

CREATE FUNCTION recovered_answer(run uuid) RETURNS void
LANGUAGE plpgsql SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE why text := provider_failure(run);
BEGIN
    UPDATE jobs SET steps = steps + 1, dispatching = false WHERE id = run;
    IF why IS NULL THEN
        UPDATE jobs SET state = 'queued', reason = NULL, failure = NULL, finished = NULL, lease_until = NULL,
            requeued = clock_timestamp(), progress = clock_timestamp() WHERE id = run;
    ELSE
        PERFORM stop_job((SELECT tender FROM jobs WHERE id = run), why);
    END IF;
END $$;

CREATE FUNCTION settle_for(claimant name, company uuid, run uuid, ticket uuid, key uuid, bill text,
                             code integer, cost numeric, result bytea, prompt integer DEFAULT NULL,
                             output_count integer DEFAULT NULL)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE current_attempt boolean := false; recover boolean := false; item authorized_jobs; pending boolean; why text;
        usable boolean := code = 200 AND cost IS NOT NULL AND result IS NOT NULL;
BEGIN
    BEGIN
        item := locked_attempt(claimant, company, run, ticket);
        IF valid_input(item) THEN
            IF item.state = 'reading' AND item.lease_until IS NOT NULL THEN
                current_attempt := item.lease_until > clock_timestamp();
                recover := NOT current_attempt AND usable;
            ELSIF item.state = 'stopped' AND item.reason = 'reconciliation' AND usable THEN
                SELECT outcome = 'expired' INTO recover FROM job_attempts
                    WHERE firm = company AND job = run AND id = ticket;
            END IF;
        END IF;
    EXCEPTION WHEN insufficient_privilege THEN
        -- Serialize late bills with claim and reconciliation, job before step.
        PERFORM FROM jobs WHERE firm = company AND id = run FOR UPDATE;
    END;
    UPDATE provider_steps p SET receipt = bill, status = code, usd = cost,
        settled = clock_timestamp(), late = NOT current_attempt, input_tokens = prompt, output_tokens = output_count,
        answer = CASE WHEN (current_attempt AND usable) OR recover THEN result END,
        answer_sha256 = CASE WHEN (current_attempt AND usable) OR recover THEN sha256(result) END
        FROM job_attempts a WHERE (p.firm,p.job,p.attempt) = (a.firm,a.job,a.id)
        AND a.worker = claimant AND p.firm = company AND p.job = run AND p.attempt = ticket
        AND p.request_key = key AND p.receipt IS NULL;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    IF recover THEN
        PERFORM recovered_answer(run);
        RETURN false;
    ELSIF NOT current_attempt THEN
        PERFORM stop_job(tender, provider_failure(run)) FROM jobs WHERE firm = company AND id = run
            AND attempt = ticket AND state = 'stopped' AND reason = 'reconciliation';
        RETURN false;
    END IF;
    SELECT EXISTS (SELECT FROM provider_steps WHERE job = run AND status IS NULL) INTO pending;
    UPDATE jobs SET steps = steps + usable::int, dispatching = pending,
        progress = CASE WHEN usable THEN clock_timestamp() ELSE progress END WHERE id = run;
    IF NOT pending THEN
        why := provider_failure(run);
        IF why IS NOT NULL THEN PERFORM stop_job(item.tender, why); END IF;
    END IF;
    RETURN usable;
END $$;

-- Migration owner only. Supply the actual recovered answer and bill. Never erase a
-- dispatch or turn a missing reply into permission to pay again.
CREATE FUNCTION reconcile_step(key uuid, bill text, cost numeric, result bytea) RETURNS void
LANGUAGE plpgsql SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE run uuid;
BEGIN
    SELECT id INTO run FROM jobs JOIN provider_steps ON job = id
        WHERE request_key = key AND state = 'stopped' AND reason = 'reconciliation' FOR UPDATE OF jobs;
    IF NOT FOUND OR result IS NULL THEN RAISE insufficient_privilege; END IF;
    UPDATE provider_steps SET receipt = bill, status = 200, usd = cost, answer = result, answer_sha256 = sha256(result)
        WHERE request_key = key AND answer IS NULL AND (usd IS NULL OR (status = 200 AND receipt = bill AND usd = cost));
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    PERFORM recovered_answer(run);
END $$;

-- Bind approval to the checked bundle, highlights and original object generations.
CREATE FUNCTION review_fingerprint(target uuid, content jsonb, evidence jsonb, inventory jsonb) RETURNS bytea
LANGUAGE sql STABLE SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT sha256(convert_to(jsonb_build_array(content, evidence, inventory,
        jsonb_agg(to_jsonb(m) ORDER BY m.version))::text, 'UTF8'))
    FROM manifests m WHERE m.tender = target
$$;

CREATE FUNCTION publish_job(company uuid, run uuid, ticket uuid, bundle jsonb, report jsonb,
                            ledger jsonb, sources jsonb, paths text[], images bytea[]) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE item authorized_jobs;
BEGIN
    item := live_job(company, run, ticket, 'reading');
    IF report->>'slug' IS DISTINCT FROM item.tender::text OR report->>'run_id' IS DISTINCT FROM run::text
        OR bundle->'meta'->>'id' IS DISTINCT FROM item.tender::text
        OR NOT provider_complete(run)
        THEN RAISE insufficient_privilege; END IF;
    IF EXISTS (SELECT FROM provider_steps WHERE job = run AND answer_sha256 IS DISTINCT FROM sha256(answer))
        THEN RAISE check_violation USING MESSAGE = 'changed reply'; END IF;
    INSERT INTO reading_pages SELECT company, run, ticket, path, image FROM unnest(paths, images) AS p(path,image)
        ON CONFLICT DO NOTHING;
    IF EXISTS (SELECT FROM jsonb_each_text(sources->'pages') s
        LEFT JOIN reading_pages p ON (p.firm,p.job,p.attempt,p.path) = (company,run,ticket,s.key)
        WHERE encode(p.digest, 'hex') IS DISTINCT FROM s.value)
        THEN RAISE check_violation USING MESSAGE = 'changed source'; END IF;
    INSERT INTO reading_results VALUES (company, run, ticket, bundle, report, ledger, sources,
        review_fingerprint(item.tender, bundle, sources, item.files));
    UPDATE jobs SET state = 'completed', lease_until = NULL, finished = clock_timestamp(),
        progress = clock_timestamp(),
        first_source = CASE WHEN first_source IS NULL AND jsonb_array_length(sources->'refs') > 0
            AND sources->'pages' <> '{}' THEN clock_timestamp() ELSE first_source END, draft = (
        SELECT jsonb_agg(jsonb_build_object('nr', p->>'nr', 'name', p->>'name', 'q', p->'q', 'unit', p->>'unit'))
        FROM jsonb_array_elements(bundle->'posts') p
    ) WHERE id = run AND lease_until > clock_timestamp();
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
END $$;

-- Only the schema owner can provision a support window. It conveys no tender rights.
-- Session deletion (including reassignment) removes the window. Never restore grants.
CREATE TABLE operator_grants (
    firm uuid, tender uuid, session uuid REFERENCES logins(id) ON DELETE CASCADE,
    approved_by uuid NOT NULL, reason text NOT NULL CHECK (reason IN ('billing','recovery','progress')),
    expires timestamptz NOT NULL CHECK (isfinite(expires)),
    PRIMARY KEY (firm,tender,session),
    FOREIGN KEY (firm,tender) REFERENCES tenders(firm,id) ON DELETE CASCADE,
    FOREIGN KEY (firm,approved_by) REFERENCES memberships(firm,person) ON DELETE CASCADE
);
CREATE TABLE operator_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), at timestamptz NOT NULL DEFAULT clock_timestamp(),
    firm uuid NOT NULL, tender uuid NOT NULL, person uuid NOT NULL REFERENCES people,
    approved_by uuid, reason text, action text NOT NULL, allowed boolean NOT NULL,
    FOREIGN KEY (firm,tender) REFERENCES tenders(firm,id)
);
ALTER TABLE operator_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE operator_audit ENABLE ROW LEVEL SECURITY;

-- Repeat the upload policy inside the definer boundary. No aggregate includes a job
-- outside this session's active approvals, even for an administrator of the same firm.
CREATE VIEW operator_scope AS
    SELECT j.firm, j.tender, j.id, g.reason, g.approved_by, least(g.expires,l.expires) AS expires
    FROM logins l JOIN assignments a ON a.person=l.person
    JOIN jobs j ON (j.firm,j.tender)=(a.firm,a.tender)
    JOIN uploads u ON (u.firm,u.tender)=(j.firm,j.tender)
    JOIN operator_grants g ON (g.firm,g.tender,g.session)=(j.firm,j.tender,l.id)
    JOIN memberships m ON (m.firm,m.person)=(g.firm,g.approved_by)
    WHERE l.digest=current_setting('estim.session',true) AND l.person=actor()
      AND m.role='admin' AND g.approved_by<>l.person
      AND (u.state='sealed' OR (u.person=l.person AND a.role='owner'));

-- A live dispatch has a reservation. Without a bill after lease loss the amount is unknown.
-- A billed late success with no stored reply still bars replay. This view has no runtime grants.
CREATE VIEW step_billing AS
    SELECT p.firm,p.job,p.usd,p.status,p.late,p.settled,p.reserved_usd,
           held, p.usd IS NULL AND NOT held AS unknown,
           p.answer IS NULL AND NOT held AND (p.status=200 OR p.usd IS NULL) AS missing,
           p.attempt, p.step, p.retry
    FROM provider_steps p JOIN jobs j ON (j.firm,j.id)=(p.firm,p.job)
    CROSS JOIN LATERAL (SELECT p.receipt IS NULL AND
        coalesce(j.lease_until>statement_timestamp(),false) AS held) current_hold;

CREATE FUNCTION operator_report(run uuid, inspect boolean) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE target operator_scope; permitted boolean; report jsonb;
BEGIN
    SELECT * INTO target FROM operator_scope WHERE id=run;
    permitted := FOUND AND target.expires > clock_timestamp();
    IF NOT inspect THEN RETURN jsonb_build_object('enabled',permitted); END IF;
    IF permitted THEN
        WITH scope AS MATERIALIZED (
            SELECT id FROM operator_scope WHERE firm=target.firm AND expires>clock_timestamp()
        ), totals AS (
            SELECT s.id, jsonb_build_object(
                'jobs',count(DISTINCT s.id),
                'usd',coalesce(sum(p.usd),0)::text,
                'known',count(p.usd),
                'late',count(*) FILTER (WHERE p.late AND p.usd IS NOT NULL),
                'failed',count(*) FILTER (WHERE p.status<>200 AND p.usd IS NOT NULL),
                'held',count(*) FILTER (WHERE p.held),
                'reserved_usd',CASE WHEN count(*) FILTER (WHERE p.held AND p.reserved_usd IS NULL)=0
                    THEN coalesce(sum(p.reserved_usd) FILTER (WHERE p.held),0)::text END,
                'unknown',count(*) FILTER (WHERE p.unknown),
                'missing',count(*) FILTER (WHERE p.missing),
                'denied',count(*) FILTER (WHERE p.status IN (401,403))
            ) AS summary
            FROM scope s LEFT JOIN step_billing p ON (p.firm,p.job)=(target.firm,s.id)
            GROUP BY GROUPING SETS ((s.id),())
        )
        SELECT jsonb_build_object('job',(SELECT summary FROM totals WHERE id=run),
                                  'firm',(SELECT summary FROM totals WHERE id IS NULL),
                                  'expires',(SELECT min(expires) FROM operator_scope
                                      WHERE id IN (SELECT id FROM scope)))
        INTO report;
        permitted := report->'job' <> 'null' AND (report->>'expires')::timestamptz > clock_timestamp();
    END IF;
    INSERT INTO operator_audit (firm,tender,person,approved_by,reason,action,allowed)
        SELECT j.firm,j.tender,a.person,target.approved_by,target.reason,'inspect',permitted
        FROM jobs j JOIN assignments a USING(firm,tender) JOIN uploads u USING(firm,tender)
        WHERE j.id=run AND a.person=actor() AND (u.state='sealed' OR (u.person=a.person AND a.role='owner'));
    IF permitted AND FOUND THEN RETURN report; END IF;
    RETURN NULL;
END $$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA estim FROM PUBLIC;
GRANT USAGE ON SCHEMA estim TO estim_app;
GRANT EXECUTE ON FUNCTION open_upload, record_upload, submit_job, cancel_job, resumable, resume_job, delete_tender,
    operator_report TO estim_app;
GRANT SELECT (firm, tender, id, submitted, state, lease_until, reason, verified_bytes, verified_files, steps, step,
              attempt, dispatching, files, preview, failure, draft,
              sealed, requeued, progress, first_source, finished, refusal) ON jobs TO estim_app;
GRANT SELECT (firm, job, phase, queued, started, heartbeat, ended, outcome) ON job_attempts TO estim_app;
GRANT EXECUTE ON FUNCTION review_fingerprint TO estim_app;
GRANT SELECT ON reading_pages, review_events TO estim_app;
GRANT SELECT (firm, job, attempt, bundle, sources, fingerprint) ON reading_results TO estim_app;
GRANT INSERT (firm, job, seq, author, who, revision, nr, before, quantity) ON review_events TO estim_app;
GRANT SELECT ON job_status, firm_buckets, tender_creators, uploads, file_versions, manifests TO estim_app;
GRANT EXECUTE ON FUNCTION reserve_attempt, release_attempt TO estim_app;
GRANT EXECUTE ON FUNCTION start_login, session_info, confirm_login, end_login, actor, invite, revoke_member, assign
    TO estim_app;
GRANT SELECT ON firms, memberships, assignments, tenders, changes TO estim_app;
GRANT SELECT ON legacy_runs, legacy_assets TO estim_app;
GRANT INSERT (firm, tender, id, run_id, kind, key, value, author, who, post) ON changes TO estim_app;
GRANT SELECT ON bid_status TO estim_app;
GRANT INSERT (firm, tender, status, amount, day, reason, note, author) ON bid_status TO estim_app;
COMMIT;
