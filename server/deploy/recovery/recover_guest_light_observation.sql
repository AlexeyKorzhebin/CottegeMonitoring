-- One recovered controller observation; not a KNX telegram or a switching time.
-- LM /scada-main/objects/main, object 2571: datadec=false, datahex=00,
-- updatetime=1795386462. Status object logging is disabled (disablelog=1).
-- Current_state is deliberately untouched. Re-running inserts no duplicate.
BEGIN;
SET LOCAL TIME ZONE 'UTC';
DO $$ BEGIN
  IF to_timestamp(1795386462) <> '2026-11-22 22:27:42+00'::timestamptz THEN
    RAISE EXCEPTION 'Recovered observation timestamp mismatch';
  END IF;
END $$;
INSERT INTO events (house_id, device_id, ts, type, ga, object_id, name, datatype, value, raw_json)
SELECT 'house', 'lm-main', to_timestamp(1795386462), 'state_observation',
       '1/2/11', 2571, 'Свет - гостевая :status', 1001, 'false'::jsonb,
       jsonb_build_object(
         'source', 'lm_object_metadata_recovery',
         'observation_kind', 'controller_value_at_updatetime',
         'recovery_id', 'guest-light-status-1795386462',
         'collected_at', '2026-12-05T23:40:12.824605+00:00',
         'endpoint', '/scada-main/objects/main',
         'object_id', 2571, 'ga', '1/2/11', 'datatype', 1001,
         'value', false, 'datahex', '00', 'updatetime_epoch', 1795386462,
         'disablelog', 1,
         'interpretation', 'Controller value observed at object update time; switching time unknown')
WHERE NOT EXISTS (
  SELECT 1 FROM events WHERE house_id = 'house' AND ga = '1/2/11'
    AND ts = to_timestamp(1795386462) AND value = 'false'::jsonb
    AND raw_json ->> 'recovery_id' = 'guest-light-status-1795386462'
);
COMMIT;
