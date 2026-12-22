-- Lets the person who uploaded a stopped reading put it back in the queue, as api/schema.sql and services.sql have it
-- since #287. resumable says whether the job may go on, resume_job puts it back, and claim_job counts deliveries from
-- then on. jobs.extra holds how many more answers a step may ask for, which the consumer reads with job_extra. ADD
-- COLUMN puts it last in jobs, where schema.sql has it. No job in the database is changed. Take a backup first and run
-- the transaction as estim_owner while no reading runs, before the consumer that calls job_extra starts. A second run
-- stops at ADD COLUMN and changes nothing.
BEGIN;
SET LOCAL search_path = estim, pg_catalog;
ALTER TABLE jobs ADD COLUMN extra jsonb NOT NULL DEFAULT '{}';
CREATE FUNCTION resumable(run uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT EXISTS (SELECT FROM jobs j JOIN uploads u USING (firm, tender) WHERE j.id = run AND u.person = actor()
        AND j.state = 'stopped' AND NOT j.recovered AND u.state = 'sealed'
        AND j.reason IN ('reader_failed','attempts_exhausted','provider_refused')
        AND coalesce(j.failure->>'reason','') NOT IN ('unsupported','too-large','input-unavailable','cut')
        AND NOT EXISTS (SELECT FROM provider_steps p WHERE p.job = run AND p.answer IS NULL AND
            (NOT p.late AND p.receipt <> '' AND p.status IN (429,500,503) AND p.usd = 0) IS NOT TRUE))
$$;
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
CREATE FUNCTION job_extra(company uuid, run uuid, ticket uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
BEGIN
    PERFORM live_job(company, run, ticket, 'reading');
    RETURN (SELECT extra FROM jobs WHERE id = run);
END $$;
REVOKE ALL ON FUNCTION resumable, resume_job, job_extra FROM PUBLIC;
GRANT EXECUTE ON FUNCTION resumable, resume_job TO estim_app;
GRANT EXECUTE ON FUNCTION job_extra TO estim_consumer;
COMMIT;
