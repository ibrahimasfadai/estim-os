-- Lets the owner of a tender delete it, as api/schema.sql has it since #263. delete_tender removes every row of the
-- tender and names its files, which the app deletes before it commits. revoke_sessions no longer signs out the people
-- assigned to a tender that is deleted. No row in the database is changed, and the app from before runs the same after
-- it. Take a backup first and run the transaction as estim_owner. The app that calls delete_tender also needs the right
-- to delete originals (infra/stores.tf). A second run stops at CREATE FUNCTION and changes nothing.
BEGIN;
SET LOCAL search_path = estim, pg_catalog;
CREATE OR REPLACE FUNCTION revoke_sessions() RETURNS trigger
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
REVOKE ALL ON FUNCTION delete_tender FROM PUBLIC;
GRANT EXECUTE ON FUNCTION delete_tender TO estim_app;
COMMIT;
