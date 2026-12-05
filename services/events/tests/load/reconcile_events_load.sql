-- Read-only post-load reconciliation. Supply run_id and accepted_posts with psql -v.
WITH run_event_occurrences AS (
    SELECT
        event_id,
        COUNT(*)::bigint AS persisted_occurrences
    FROM event_occurrence
    WHERE ingestion_key LIKE 'events-load:' || :'run_id' || ':%'
    GROUP BY event_id
)
SELECT
    event.id,
    event.occurrence_count,
    run_event_occurrences.persisted_occurrences,
    run_event_occurrences.persisted_occurrences - 1 AS persisted_load_occurrences,
    event.occurrence_count = run_event_occurrences.persisted_occurrences
        AS event_count_matches_occurrence_rows,
    run_event_occurrences.persisted_occurrences = 1 + :'accepted_posts'::bigint
        AS persisted_count_matches_accepted_posts
FROM event
JOIN run_event_occurrences ON run_event_occurrences.event_id = event.id
WHERE event.title = 'Events load ' || :'run_id' || ' repeated registration';
