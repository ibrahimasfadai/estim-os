-- Adds the bid status of #226 to the Finland development database, as schema.sql defines it: the table bid_status, its
-- two policies and the app's grants on it. Nothing the app, the consumer or a function reads from before changes, so
-- the app from before runs the same after it, and the app that lists and sets a status needs it. Take a backup first
-- and run the transaction as estim_owner. A second run stops at CREATE TABLE and changes nothing.
BEGIN;
SET LOCAL search_path = estim, pg_catalog;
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
GRANT SELECT ON bid_status TO estim_app;
GRANT INSERT (firm, tender, status, amount, day, reason, note, author) ON bid_status TO estim_app;
COMMIT;
