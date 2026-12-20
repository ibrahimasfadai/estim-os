-- Development only. Load after services.sql with reader LOGIN IN ROLE estim_consumer
-- and a separate scheduler service login inheriting estim_wake.
BEGIN;
SET LOCAL search_path = estim, pg_catalog;

-- authorized_jobs filters by session_user. The observer never impersonates the reader.
-- Include leased and expired work. Only claim_job may decide its next outcome.
CREATE FUNCTION reader_needed() RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, estim, pg_temp AS $$
    SELECT EXISTS (
        SELECT FROM job_rights JOIN uploads USING (firm, tender, person)
          JOIN jobs j USING (firm, tender, person, suffix)
        WHERE login = 'reader' AND j.state IN ('pending_verification','queued','reading')
    )
$$;
REVOKE ALL ON FUNCTION reader_needed() FROM PUBLIC;
GRANT USAGE ON SCHEMA estim TO estim_wake;
GRANT EXECUTE ON FUNCTION reader_needed() TO estim_wake, reader;
COMMIT;
