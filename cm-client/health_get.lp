<?
require('apps')
local json = require('json')

local function num(key)
  local v = storage.get(key)
  if v == nil or v == '' then return nil end
  return tonumber(v)
end

local function bool(key)
  local v = storage.get(key)
  return v == true or v == 'true' or v == 1 or v == '1'
end

local now = os.time()
local heartbeat = num('cm_heartbeat')
local started = num('cm_started_ts')
local mqtt = bool('cm_mqtt_connected') or bool('mqtt_connected')
local last_event = num('cm_last_event_ts')

local out = {
  ok = true,
  ts = now,
  mqtt_connected = mqtt,
  heartbeat = heartbeat,
  heartbeat_age = heartbeat and (now - heartbeat) or nil,
  last_event_ts = last_event,
  last_event_age = last_event and (now - last_event) or nil,
  started_ts = started,
  uptime = started and (now - started) or nil,
  reconnect_count = num('cm_reconnect_count') or 0,
  last_connect_ts = num('cm_last_connect_ts'),
  last_disconnect_ts = num('cm_last_disconnect_ts'),
  history_pending = num('cm_history_pending') or 0,
  history_bytes = num('cm_history_bytes') or 0,
  history_rejected = num('cm_history_rejected') or 0,
  history_error = tostring(storage.get('cm_history_error') or ''),
  last_error = tostring(storage.get('cm_last_error') or ''),
  watchdog_restarts = num('cm_watchdog_restarts') or 0,
  watchdog_last_reason = tostring(storage.get('cm_watchdog_last_reason') or ''),
  watchdog_last_restart = num('cm_watchdog_last_restart'),
  dropped_throttle = num('cm_dropped_throttle') or 0,
  dropped_nofind = num('cm_dropped_nofind') or 0,
  last_snapshot_ts = num('cm_last_snapshot_ts'),
}

if setheader then setheader('Content-Type', 'application/json; charset=utf-8') end
print(json.encode(out))
?>
