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
    name text NOT NULL, run_id text CHECK (run_id ~ '^[A-Za-z0-9_-]+$'), UNIQUE (firm, id)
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
CREATE POLICY read_changes ON changes FOR SELECT USING (
    (firm, tender) IN (SELECT firm, tender FROM assignments)
);
CREATE POLICY edit ON changes FOR INSERT WITH CHECK (
    author = (SELECT actor()) AND (firm, tender) IN (
        SELECT firm, tender FROM assignments WHERE role IN ('editor', 'owner')
    ) AND (firm, tender, run_id) IN (SELECT firm, id, run_id FROM tenders)
);

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA estim FROM PUBLIC;
GRANT USAGE ON SCHEMA estim TO estim_app;
GRANT EXECUTE ON FUNCTION reserve_attempt, release_attempt TO estim_app;
GRANT EXECUTE ON FUNCTION start_login, session_info, confirm_login, end_login, actor, invite, revoke_member, assign
    TO estim_app;
GRANT SELECT ON firms, memberships, assignments, tenders, changes TO estim_app;
GRANT INSERT (firm, tender, id, run_id, kind, key, value, author, who, post) ON changes TO estim_app;
COMMIT;
