-- Apply as the schema owner after api/schema.sql. Provision three disjoint roles first.
BEGIN;
SET LOCAL search_path = estim, pg_catalog;
CREATE TABLE part_grants (
    token uuid PRIMARY KEY DEFAULT gen_random_uuid(), firm uuid, job uuid, attempt uuid,
    version uuid NOT NULL, piece integer NOT NULL, expires timestamptz NOT NULL DEFAULT now() + interval '45 seconds',
    FOREIGN KEY (firm, job, attempt) REFERENCES job_attempts (firm, job, id)
);
CREATE TABLE call_grants (
    token uuid PRIMARY KEY DEFAULT gen_random_uuid(), firm uuid, job uuid, attempt uuid,
    media jsonb NOT NULL DEFAULT '[]', sealed boolean NOT NULL DEFAULT false,
    step text NOT NULL, request_key uuid NOT NULL, fingerprint bytea NOT NULL, section text,
    expires timestamptz NOT NULL DEFAULT now() + interval '60 seconds', used boolean NOT NULL DEFAULT false,
    FOREIGN KEY (firm, job, attempt) REFERENCES job_attempts (firm, job, id)
);
ALTER TABLE part_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE call_grants ENABLE ROW LEVEL SECURITY;

CREATE FUNCTION issue_part(company uuid, run uuid, ticket uuid, phase text, version uuid, piece integer, expected bigint)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE permit uuid; item authorized_jobs;
BEGIN
    item := live_job(company, run, ticket, phase);
    IF NOT EXISTS (SELECT FROM file_versions WHERE tender = item.tender AND id = version
                   AND piece >= 0 AND generations[piece+1] = expected) THEN RAISE insufficient_privilege; END IF;
    DELETE FROM part_grants WHERE expires <= now();
    INSERT INTO part_grants (firm, job, attempt, version, piece)
        VALUES (company, run, ticket, version, piece) RETURNING token INTO permit;
    RETURN permit;
END $$;

-- The broker accepts only a random permit. Resolve again after I/O, consuming it before returning bytes.
CREATE FUNCTION resolve_part(permit uuid, consume boolean)
RETURNS TABLE (suffix text, tender uuid, version uuid, piece integer, size bigint, digest text, generation bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE g part_grants; a job_attempts; item authorized_jobs;
BEGIN
    SELECT * INTO STRICT g FROM part_grants WHERE token = permit AND expires > clock_timestamp();
    SELECT * INTO STRICT a FROM job_attempts WHERE (firm,job,id) = (g.firm,g.job,g.attempt);
    item := claimed_job(a.worker, a.firm, a.job, a.id, a.phase, true);
    IF consume THEN
        DELETE FROM part_grants WHERE token = permit AND expires > clock_timestamp();
        IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    END IF;
    RETURN QUERY SELECT item.suffix, item.tender, v.id, g.piece,
        least(4194304, v.size - g.piece * 4194304::bigint), v.digests[g.piece+1], v.generations[g.piece+1]
        FROM file_versions v WHERE v.tender = item.tender AND v.id = g.version;
END $$;

CREATE FUNCTION replay_step(company uuid, run uuid, ticket uuid, label text, key uuid, hash bytea)
RETURNS TABLE (request_key uuid, answer bytea)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT * FROM dispatch_for(session_user, company, run, ticket, label, key, hash, false, NULL)
$$;

CREATE FUNCTION issue_call(company uuid, run uuid, ticket uuid, label text, key uuid, hash bytea, section text)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE permit uuid;
BEGIN
    PERFORM live_job(company, run, ticket, 'reading');
    DELETE FROM call_grants WHERE NOT used AND expires <= now() AND media = '[]';
    INSERT INTO call_grants (firm, job, attempt, step, request_key, fingerprint, section)
        VALUES (company, run, ticket, label, key, hash, section) RETURNING token INTO permit;
    RETURN permit;
END $$;

-- Check before admission and again after holding the budget. The second commit is the dispatch barrier.
CREATE FUNCTION resolve_call(permit uuid, hash bytea, reserve boolean,
                             engine text DEFAULT NULL, hold numeric DEFAULT NULL)
RETURNS TABLE (run uuid, key uuid) LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE g call_grants; a job_attempts;
BEGIN
    SELECT * INTO STRICT g FROM call_grants WHERE token = permit AND fingerprint = hash AND NOT used
        AND expires > clock_timestamp();
    SELECT * INTO STRICT a FROM job_attempts WHERE (firm,job,id) = (g.firm,g.job,g.attempt);
    IF octet_length(hash) = 0 THEN
        -- A balance grant has no model request and can never reserve a step.
        IF reserve THEN RAISE insufficient_privilege; END IF;
        PERFORM claimed_job(a.worker, a.firm, a.job, a.id, 'reading', true);
        DELETE FROM call_grants WHERE token = permit AND expires > clock_timestamp();
        IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
        RETURN QUERY SELECT g.job, g.request_key;
        RETURN;
    END IF;
    IF reserve AND NOT g.sealed THEN RAISE insufficient_privilege; END IF;
    PERFORM dispatch_for(a.worker, a.firm, a.job, a.id, g.step, g.request_key, hash, reserve, g.section, engine, hold);
    IF reserve THEN
        UPDATE call_grants SET used = true, media = '[]' WHERE token = permit AND NOT used AND expires > clock_timestamp();
        IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    END IF;
    RETURN QUERY SELECT g.job, g.request_key;
END $$;

-- Only the gateway records object generations. One live permit owns an ordered,
-- append-only list. Never renew a stale permit or allow a second dispatch to take it.
CREATE FUNCTION stage_piece(permit uuid, hash bytea, ordinal integer, object_id uuid, generation bigint)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    PERFORM resolve_call(permit, hash, false);
    UPDATE call_grants SET media = media || jsonb_build_array(jsonb_build_array(object_id, generation)),
        expires = clock_timestamp() + interval '60 seconds'
        WHERE token = permit AND NOT sealed AND NOT used AND expires > clock_timestamp()
        AND jsonb_array_length(media) = ordinal AND ordinal < 2048 AND generation > 0;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
END $$;

CREATE FUNCTION seal_media(permit uuid, hash bytea) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE pieces jsonb;
BEGIN
    PERFORM resolve_call(permit, hash, false);
    UPDATE call_grants SET sealed = true WHERE token = permit AND NOT sealed AND NOT used
        AND expires > clock_timestamp() RETURNING media INTO STRICT pieces;
    RETURN pieces;
END $$;

-- Abandoning a transfer cannot cancel a dispatch or erase an outstanding bill.
-- A gateway also collects expired transfers left behind by a dead consumer.
CREATE FUNCTION discard_media(permit uuid, dispatched boolean) RETURNS SETOF jsonb
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
    DELETE FROM call_grants WHERE NOT used AND
        ((token = permit AND sealed = dispatched) OR (NOT dispatched AND expires <= clock_timestamp()))
        RETURNING media
$$;

CREATE FUNCTION settle_call(permit uuid, bill text, code integer, cost numeric, result bytea,
                            prompt integer DEFAULT NULL, output_count integer DEFAULT NULL)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
DECLARE g call_grants; a job_attempts;
BEGIN
    DELETE FROM call_grants WHERE token = permit AND used RETURNING * INTO STRICT g;
    SELECT * INTO STRICT a FROM job_attempts WHERE (firm,job,id) = (g.firm,g.job,g.attempt);
    IF NOT EXISTS (SELECT FROM provider_steps WHERE request_key = g.request_key
                   AND step = g.step AND fingerprint = g.fingerprint) THEN
        result := NULL;
    END IF;
    RETURN settle_for(a.worker, a.firm, a.job, a.id, g.request_key, bill, code, cost, result, prompt, output_count);
END $$;

REVOKE ALL ON FUNCTION stage_piece, seal_media, discard_media FROM PUBLIC;
REVOKE ALL ON FUNCTION issue_part, resolve_part, replay_step, issue_call, resolve_call, settle_call FROM PUBLIC;
GRANT USAGE ON SCHEMA estim TO estim_consumer, estim_parts, estim_gateway;
GRANT EXECUTE ON FUNCTION claim_job, renew_job, step_job, fail_job, verify_file, seal_job, publish_job,
    checkpoint_job, job_cuts, job_extra, save_cut, issue_part, replay_step, issue_call TO estim_consumer;
GRANT EXECUTE ON FUNCTION resolve_part TO estim_parts;
GRANT EXECUTE ON FUNCTION resolve_call, stage_piece, seal_media, discard_media, settle_call TO estim_gateway;
COMMIT;
