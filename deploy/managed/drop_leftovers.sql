-- Removes from the Finland development database what main's SQL does not create, so its catalog equals a database
-- built from schema.sql, services.sql and wake.sql. Two groups are left there. The abandoned d01 release design of
-- 21 Dec 2026 added the release gate, the reader's start tickets and the role estim_drain. #221 removed paid_step,
-- receive_step and every grant to estim_worker from schema.sql. Nothing in main uses any of these.
-- Take a backup first, and run the transaction as estim_owner. It locks jobs last and gives up after 5 s waiting for
-- any lock, so the app's reads of jobs never queue behind it for longer. A second run stops at the first DROP and
-- changes nothing.
-- estim_owner cannot drop the two roles, and no login holds ADMIN OPTION on them, so Cloud SQL removes them
-- afterwards: gcloud sql users delete estim_drain --instance estim-dev --project "$PROJECT", then estim_worker.
BEGIN;
SET LOCAL search_path = estim, pg_catalog;
SET LOCAL lock_timeout = '5s';
DROP TABLE release_gate, reader_starts;
DROP TRIGGER admit_job ON jobs;
DROP FUNCTION admit_work(), hold_queue(jsonb, timestamptz), reopen_queue(jsonb),
    reserve_start(uuid, timestamptz), accept_start(uuid),
    paid_step(uuid, uuid, uuid, text, uuid, bytea, boolean, text, text, numeric),
    receive_step(uuid, uuid, uuid, uuid, text, integer, numeric, bytea, integer, integer);
REVOKE USAGE ON SCHEMA estim FROM estim_drain, estim_worker;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA estim FROM estim_worker;
COMMIT;
