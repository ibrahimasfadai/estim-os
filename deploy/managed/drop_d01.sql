-- Removes what the abandoned d01 release design added to the Finland development database on 21 Dec 2026:
-- the release gate of its drain.sql, the start tickets of its wake.sql and the estim_drain role. Afterwards the
-- database again matches services.sql and wake.sql. Nothing in the app, the parts or wake image, or the reader uses
-- these objects. Take a backup first, and run the transaction as estim_owner. A second run stops at the first DROP
-- and changes nothing. Then a role administrator holding ADMIN OPTION on estim_drain runs the last statement in its
-- own session, as one created the role.
BEGIN;
SET LOCAL search_path = estim, pg_catalog;
DROP TRIGGER admit_job ON jobs;
DROP TRIGGER admit_start ON reader_starts;
DROP FUNCTION admit_work(), hold_queue(jsonb, timestamptz), reopen_queue(jsonb),
    reserve_start(uuid, timestamptz), accept_start(uuid);
DROP TABLE release_gate, reader_starts;
REVOKE USAGE ON SCHEMA estim FROM estim_drain;
COMMIT;

DROP ROLE estim_drain;
