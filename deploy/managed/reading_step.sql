-- Adds the reading's named step and each file's pages read to the Finland development database, as schema.sql and
-- services.sql define them since #226. The consumer reports the step with step_job, claim_job clears it for a new
-- attempt, checkpoint_job keeps each checked group's pages by file, and the app reads the step through job_status.
-- ADD COLUMN puts step last in jobs, where schema.sql has it. authorized_jobs names its columns, without step, as the
-- view stored on Finland already does, so it stays as it is. locked_attempt fills a row of it by those names, not
-- by j.*, which would put step where expires belongs. Take a backup first and run the transaction as
-- estim_owner before the consumer that calls step_job starts. A second run stops at ADD COLUMN and changes nothing.
BEGIN;
SET LOCAL search_path = estim, pg_catalog;
ALTER TABLE jobs ADD COLUMN step text CHECK (step IN ('facts','build','link'));
CREATE OR REPLACE VIEW job_status WITH (security_invoker = true) AS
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
GRANT SELECT (step) ON jobs TO estim_app;
CREATE OR REPLACE FUNCTION locked_attempt(claimant name, company uuid, run uuid, ticket uuid)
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
CREATE OR REPLACE FUNCTION claim_job(can_read boolean)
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
        -- Each phase gets its initial attempt and at most two replacements across all workers.
        ELSIF (SELECT count(*) FROM job_attempts a WHERE a.firm = item.firm AND a.job = item.id
                   AND a.phase = claim_job.phase) >= 3 THEN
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
CREATE FUNCTION step_job(company uuid, run uuid, ticket uuid, named text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    PERFORM live_job(company, run, ticket, 'reading');
    UPDATE jobs SET step = named WHERE id = run AND lease_until > clock_timestamp();
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
END $$;
REVOKE ALL ON FUNCTION step_job FROM PUBLIC;
GRANT EXECUTE ON FUNCTION step_job TO estim_consumer;
CREATE OR REPLACE FUNCTION checkpoint_job(company uuid, run uuid, ticket uuid, inventory jsonb, snapshot jsonb,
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
COMMIT;
