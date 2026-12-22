-- Lets a managed reading try a model step 8 times, as api/schema.sql has it since #224: provider_steps.retry turns from
-- a flag into the try's number, 0 to 7, and retryable allows the next try until the eighth. dispatch_for takes a new
-- key after any try that may be repeated as the step's next try. A type change needs the generated column dropped
-- first, and step_billing, which names retry, made again; ADD COLUMN puts retryable last, where schema.sql has it.
-- Take a backup first and run the transaction as estim_owner while no reading runs. A second run ends in the same
-- schema.
BEGIN;
SET LOCAL search_path = estim, pg_catalog;
DROP VIEW step_billing;
ALTER TABLE provider_steps DROP COLUMN retryable;
ALTER TABLE provider_steps ALTER COLUMN retry DROP DEFAULT, ALTER COLUMN retry TYPE integer USING retry::integer,
    ALTER COLUMN retry SET DEFAULT 0;
ALTER TABLE provider_steps ADD COLUMN retryable boolean GENERATED ALWAYS AS (retry < 7 AND NOT late AND settled IS NOT NULL AND
        receipt <> '' AND status IN (429,500,503) AND usd IS NOT DISTINCT FROM 0) STORED NOT NULL;
CREATE VIEW step_billing AS
    SELECT p.firm,p.job,p.usd,p.status,p.late,p.settled,p.reserved_usd,
           held, p.usd IS NULL AND NOT held AS unknown,
           p.answer IS NULL AND NOT held AND (p.status=200 OR p.usd IS NULL) AS missing,
           p.attempt, p.step, p.retry
    FROM provider_steps p JOIN jobs j ON (j.firm,j.id)=(p.firm,p.job)
    CROSS JOIN LATERAL (SELECT p.receipt IS NULL AND
        coalesce(j.lease_until>statement_timestamp(),false) AS held) current_hold;
CREATE OR REPLACE FUNCTION dispatch_for(claimant name, company uuid, run uuid, ticket uuid, label text, key uuid, hash bytea,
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
COMMIT;
