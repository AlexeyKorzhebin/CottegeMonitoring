-- Cottage Monitoring MQTT Client Daemon v1.2.0
-- Compact MQTT+cmd+meta+localbus + event batching. Always pump loop(); treat only numeric nonzero as error.
storage.set('cm_force_restart', nil)
storage.set('cm_started_ts', os.time())
storage.set('cm_heartbeat', os.time())
storage.set('cm_mqtt_connected', false)
storage.set('mqtt_connected', false)
storage.set('cm_last_error', '')
storage.set('cm_reconnect_count', 0)
-- Baseline for watchdog events_stale check; refreshed via hb() on each localbus event
storage.set('cm_last_event_ts', os.time())
storage.set('cm_boot', 'v120_start')

local config = require('config')
local json = require('json')
local mqtt = require('mosquitto')
local grp = grp
local lb = require('localbus').new(0.5)

local RECONNECT_MIN, RECONNECT_MAX, KEEPALIVE = 2, 60, 60
local CHUNK_SIZE, HEALTH_INTERVAL, HB_INTERVAL = 100, 60, 3

local function cfg(k, d) return config.get('cottage-monitoring', k, d) end
local function set_err(e) pcall(storage.set, 'cm_last_error', tostring(e or '')) end
local function loop_failed(rc)
  -- LM binding: success may be true/nil/0; only numeric ~= 0 is an error
  return type(rc) == 'number' and rc ~= 0
end
-- IMPORTANT: never use `ok and v or nil` — when v is false, Lua yields nil.
local function safe_getvalue(addr)
  local okv, v = pcall(grp.getvalue, addr)
  if okv then return v end
  return nil
end
-- Normalize common bool encodings from MQTT/JSON (do NOT map nil→false:
-- nil must stay nil so non-bool commands are not corrupted).
local function coerce_cmd_value(v)
  if v == 0 or v == '0' or v == 'false' or v == 'False' then return false end
  if v == 1 or v == '1' or v == 'true' or v == 'True' then return true end
  return v
end

local C = {
  house_id = cfg('house_id', '') or '',
  device_id = cfg('device_id', '') or '',
  env_mode = cfg('env_mode', 'prod') or 'prod',
  mqtt_host = cfg('mqtt_host', '') or '',
  mqtt_port = tonumber(cfg('mqtt_port', 8883)) or 8883,
  mqtt_username = cfg('mqtt_username', '') or '',
  mqtt_password = cfg('mqtt_password', '') or '',
  client_id = cfg('client_id', '') or '',
  buffer_size = tonumber(cfg('buffer_size', 1000)) or 1000,
  loop_sleep = tonumber(cfg('loop_sleep', 0.25)) or 0.25,
  throttle = tonumber(cfg('throttle', 0)) or 0,
  event_sleep = tonumber(cfg('event_sleep', 0)) or 0,
  snapshot_interval = tonumber(cfg('snapshot_interval', 300)) or 300,
  batch_interval = tonumber(cfg('batch_interval', 1.5)) or 1.5,
  batch_max_size = tonumber(cfg('batch_max_size', 50)) or 50,
  mqtt_cafile = cfg('mqtt_cafile', '') or '',
}
do
  local tv = tostring(cfg('mqtt_tls_verify', '') or ''):lower()
  C.mqtt_tls_verify = (tv == '1' or tv == 'true' or tv == 'yes')
end
if C.client_id == '' or C.client_id == 'auto' then C.client_id = C.house_id .. '-' .. C.device_id end
C.base = ((C.env_mode == 'dev') and 'dev/' or '') .. 'cm/' .. C.house_id .. '/' .. C.device_id .. '/v1/'

local S = {
  client = nil, connected = false, seq = 0,
  reconnect_delay = RECONNECT_MIN,
  reconnect_count = 0,
  next_reconnect_ts = 0, started_ts = os.time(),
  last_health_pub_ts = 0, meta_sent = false,
  last_evt_ts = 0, evt_count = 0,
  last_hb_ts = 0, last_batch_flush_ts = os.time(),
  last_event_ts = os.time(), last_event_ts_written = os.time(),
  dropped_throttle = 0, dropped_nofind = 0, last_snapshot_ts = 0,
  dropped_throttle_written = 0, dropped_nofind_written = 0, last_snapshot_ts_written = 0,
  restart_at = nil,
}
-- BEGIN DURABLE HISTORY
-- Disk journal + numeric offsets: backlog payloads stay on disk, not Lua RAM.
-- close() protects process restarts; Lua has no fsync primitive (power-loss caveat).
local function new_history(path, max_events, max_bytes, encode, decode)
  local q = { offsets = {}, head = 1, tail = 0, pending = 0, seq = 0,
    bytes = 0, inflight = nil, error = '' }
  local function read_event(offset, file)
    file:seek('set', offset)
    local line = file:read('*l')
    local ok, record = pcall(decode, line or '')
    if ok and type(record) == 'table' then return record.event end
  end
  local function replace()
    local tmp = path .. '.tmp'
    local out, err = io.open(tmp, 'w')
    if not out then return nil, err end
    local input = io.open(path, 'r')
    local offsets = {}
    local line = encode({ checkpoint = q.seq, stream_id = q.stream_id }) .. '\n'
    local ok, why = out:write(line)
    local bytes = #line
    if ok then
      for i = q.head, q.tail do
        local event = input and read_event(q.offsets[i], input)
        if not event then ok, why = nil, 'history read failed'; break end
        line = encode({ event = event }) .. '\n'
        offsets[#offsets + 1] = bytes
        ok, why = out:write(line)
        bytes = bytes + #line
        if not ok then break end
      end
    end
    if input then input:close() end
    local closed, cerr = out:close()
    if not ok or not closed then return nil, why or cerr end
    local renamed, rerr = os.rename(tmp, path)
    if not renamed then return nil, rerr end
    q.offsets, q.head, q.tail, q.bytes = offsets, 1, #offsets, bytes
    return true
  end
  local f = io.open(path, 'r')
  if f then
    while true do
      local offset = f:seek()
      local line = f:read('*l')
      if not line then break end
      q.bytes = f:seek()
      local incomplete_line = q.bytes == offset + #line
      if incomplete_line then q.torn_tail = true end
      local ok, record = pcall(decode, line)
      if not ok or type(record) ~= 'table' then
        -- A crash can tear the final append. Preserve valid prefix by atomic
        -- rewrite; skip no middle records and never invent an ACK.
        if incomplete_line and f:read(1) == nil then q.torn_tail = true
        else q.error = 'history journal corrupt (complete record); preserve file' end
        break
      end
      if record.checkpoint then
        q.seq = math.max(q.seq, record.checkpoint)
        if record.stream_id then q.stream_id = record.stream_id end
      end
      if record.event then
        q.seq = math.max(q.seq, tonumber(record.event.event_id) or 0)
        q.tail = q.tail + 1; q.offsets[q.tail] = offset; q.pending = q.pending + 1
      elseif record.ack then
        while q.pending > 0 and (q.seq - q.pending + 1) <= record.ack do
          q.offsets[q.head] = nil; q.head = q.head + 1; q.pending = q.pending - 1
        end
      end
    end
    f:close()
    if q.bytes > 0 and not q.stream_id then
      q.error = 'history legacy journal has no stream_id; preserve file; operator migration required'
    end
    if q.torn_tail and q.error == '' then
      local ok, err = replace()
      if not ok then q.error = 'history torn-tail repair failed: ' .. tostring(err) end
    end
  end
  if not q.stream_id and q.error == '' then
    -- Kernel randomness avoids reusing event identities after spool recreation.
    local random = io.open('/dev/urandom', 'rb')
    local bytes = random and random:read(16)
    if random then random:close() end
    if bytes and #bytes == 16 then
      q.stream_id = (bytes:gsub('.', function(c) return string.format('%02x', string.byte(c)) end))
      local ok, err = replace()
      if not ok then q.error = 'history stream checkpoint failed: ' .. tostring(err) end
    else
      q.error = 'history stream randomness unavailable'
    end
  end
  local function append(record)
    local limit = record.ack and max_bytes or (max_bytes - 1024)
    if q.error ~= '' then return nil, q.error end
    local line = encode(record) .. '\n'
    if q.bytes + #line > limit and q.head == 1 then
      return nil, 'history disk limit reached'
    end
    if q.bytes + #line > limit or q.head > 10000 then
      local ok, err = replace()
      if not ok then return nil, err end
      if q.bytes + #line > limit then return nil, 'history disk limit reached' end
    end
    local out, err = io.open(path, 'a')
    if not out then return nil, err end
    local offset = q.bytes
    local ok, why = out:write(line)
    local closed, cerr = out:close()
    if not ok or not closed then
      q.error = 'history journal write failed: ' .. tostring(why or cerr)
      return nil, q.error
    end
    q.bytes = q.bytes + #line
    return true, offset
  end
  function q:add(event)
    if self.pending >= max_events then return nil, 'history event limit reached' end
    event.event_id = tostring(self.seq + 1)
    local ok, offset = append({ event = event })
    if not ok then return nil, offset end
    self.seq = self.seq + 1; self.tail = self.tail + 1
    self.offsets[self.tail] = offset; self.pending = self.pending + 1
    return true
  end
  function q:batch(size)
    if self.error ~= '' then return nil end
    if self.inflight then return self.inflight end
    if self.pending == 0 then return nil end
    local input, err = io.open(path, 'r')
    if not input then self.error = tostring(err); return nil end
    local events = {}
    for i = self.head, math.min(self.tail, self.head + size - 1) do
      local event = read_event(self.offsets[i], input)
      if not event then input:close(); self.error = 'history read failed'; return nil end
      events[#events + 1] = event
    end
    input:close()
    self.inflight = { stream_id = self.stream_id, batch_id = events[1].event_id .. ':' .. events[#events].event_id, events = events }
    return self.inflight
  end
  function q:ack(id, stream_id)
    if stream_id ~= self.stream_id then return false end
    if not self.inflight or self.inflight.batch_id ~= id then return false end
    local last = tonumber(self.inflight.events[#self.inflight.events].event_id)
    local ok, err = append({ ack = last })
    if not ok then return nil, err end
    while self.pending > 0 and (self.seq - self.pending + 1) <= last do
      self.offsets[self.head] = nil; self.head = self.head + 1; self.pending = self.pending - 1
    end
    self.inflight = nil
    return true
  end
  return q
end
-- END DURABLE HISTORY
local history = new_history(
  cfg('history_path', '/home/apps/store/daemon/cottage-monitoring/history.jsonl'),
  math.max(1, tonumber(cfg('history_max_events', 300000)) or 300000),
  math.max(4096, tonumber(cfg('history_max_bytes', 134217728)) or 134217728), json.encode, json.decode)
local history_retry_at, history_rejected = 0, 0

local buffer = {}
local event_batch = {}

local function hb(force)
  local now = os.time()
  if not force and (now - S.last_hb_ts) < HB_INTERVAL then return end
  S.last_hb_ts = now
  pcall(storage.set, 'cm_heartbeat', now)
  pcall(storage.set, 'cm_mqtt_connected', S.connected and true or false)
  pcall(storage.set, 'mqtt_connected', S.connected and true or false)
  pcall(storage.set, 'cm_history_pending', history.pending)
  pcall(storage.set, 'cm_history_bytes', history.bytes)
  pcall(storage.set, 'cm_history_rejected', history_rejected)
  pcall(storage.set, 'cm_history_error', history.error)
  -- Piggyback: persist last localbus event ts (watchdog G1) without extra write rate
  if S.last_event_ts ~= S.last_event_ts_written then
    S.last_event_ts_written = S.last_event_ts
    pcall(storage.set, 'cm_last_event_ts', S.last_event_ts)
  end
  if S.dropped_throttle ~= S.dropped_throttle_written then
    S.dropped_throttle_written = S.dropped_throttle
    pcall(storage.set, 'cm_dropped_throttle', S.dropped_throttle)
  end
  if S.dropped_nofind ~= S.dropped_nofind_written then
    S.dropped_nofind_written = S.dropped_nofind
    pcall(storage.set, 'cm_dropped_nofind', S.dropped_nofind)
  end
  if S.last_snapshot_ts ~= S.last_snapshot_ts_written then
    S.last_snapshot_ts_written = S.last_snapshot_ts
    pcall(storage.set, 'cm_last_snapshot_ts', S.last_snapshot_ts)
  end
end

local function do_pub(rel, payload, qos, retain)
  local full = C.base .. rel
  if S.connected and S.client then
    pcall(function() S.client:publish(full, payload, qos or 1, retain or false) end)
  elseif C.buffer_size > 0 then
    table.insert(buffer, { topic = full, payload = payload, qos = qos or 1, retain = retain or false })
    while #buffer > C.buffer_size do table.remove(buffer, 1) end
  end
end

-- Flush live state batch + retained state/ga (deduped by GA).
local function flush_batch()
  if #event_batch == 0 then return end
  local state_by_ga = {}
  for _, item in ipairs(event_batch) do
    state_by_ga[item.ga_safe] = item.state
  end
  local states_arr = {}
  for ga_safe, st in pairs(state_by_ga) do
    st.ga = ga_safe
    table.insert(states_arr, st)
  end
  if #states_arr > 0 then
    do_pub('state/batch', json.encode({ states = states_arr }), 1, false)
    local pub_cnt = 0
    for _, st in ipairs(states_arr) do
      do_pub('state/ga/' .. st.ga, json.encode({
        ts = st.ts, value = st.value, datatype = st.datatype or 0,
      }), 1, true)
      pub_cnt = pub_cnt + 1
      if pub_cnt >= 30 then pub_cnt = 0; os.sleep(0.02) end
    end
  end
  event_batch = {}
  S.last_batch_flush_ts = os.time()
end

local function publish_meta()
  local all = grp.all() or {}
  local sorted = {}
  for _, o in ipairs(all) do if o.address then table.insert(sorted, o) end end
  table.sort(sorted, function(a, b) return (a.address or '') < (b.address or '') end)
  local addrs = {}
  for _, o in ipairs(sorted) do table.insert(addrs, o.address or '') end
  local schema_hash = ''
  local ok, encdec = pcall(require, 'encdec')
  if ok and encdec and encdec.sha256 then schema_hash = 'sha256:' .. (encdec.sha256(json.encode(addrs)) or '') end
  local count, ts = #sorted, os.time()
  local function fmt(o)
    return { id = o.id, address = o.address or '', name = o.name or '', datatype = o.datatype or 0,
      units = o.units or '', tags = o.tagcache or o.tags or '', comment = o.comment or '' }
  end
  if count <= CHUNK_SIZE then
    local objects = {}
    for _, o in ipairs(sorted) do table.insert(objects, fmt(o)) end
    do_pub('meta/objects', json.encode({ ts = ts, schema_version = 1, schema_hash = schema_hash, count = count, objects = objects }), 1, true)
  else
    local total = math.ceil(count / CHUNK_SIZE)
    for n = 1, total do
      local a, b = (n - 1) * CHUNK_SIZE + 1, math.min(n * CHUNK_SIZE, count)
      local objects = {}
      for i = a, b do table.insert(objects, fmt(sorted[i])) end
      do_pub('meta/objects/chunk/' .. n, json.encode({ ts = ts, schema_version = 1, schema_hash = schema_hash, count = count, chunk_no = n, chunk_total = total, objects = objects }), 1, true)
      if n < total then os.sleep(0.02) end
    end
  end
  local pub_cnt = 0
  for _, o in ipairs(sorted) do
    local val = o.value
    if val == nil then val = safe_getvalue(o.address) end
    do_pub('state/ga/' .. (o.address or ''):gsub('/', '-'), json.encode({ ts = ts, value = val, datatype = o.datatype or 0 }), 1, true)
    pub_cnt = pub_cnt + 1
    if pub_cnt >= 30 then pub_cnt = 0; os.sleep(0.02) end
  end
  S.last_snapshot_ts = os.time()
end

local function setup_client()
  local client = mqtt.new(C.client_id, true)
  client:login_set(C.mqtt_username, C.mqtt_password)
  client:version_set(mqtt.PROTOCOL_V311)
  if C.mqtt_tls_verify then
    local ca = C.mqtt_cafile
    if ca == '' then
      ca = '/data/apps/store/data/cottage-monitoring/certs/isrg-root-x1.pem'
    end
    pcall(function() client:tls_set(ca) end)
    pcall(function() client:tls_insecure_set(false) end)
  else
    pcall(function() client:tls_insecure_set(true) end)
  end
  client:will_set(C.base .. 'status/offline', json.encode({ ts = os.time(), status = 'offline' }), 1, true)
  client:callback_set('ON_CONNECT', function()
    S.connected = true
    S.reconnect_delay = RECONNECT_MIN
    S.next_reconnect_ts = 0
    pcall(storage.set, 'cm_last_connect_ts', os.time())
    -- Reset stale disconnect mark: otherwise a later brief 'cm_mqtt_connected=false'
    -- makes watchdog compute mqtt_offline age from a days-old disconnect (R-016 G3)
    pcall(storage.set, 'cm_last_disconnect_ts', 0)
    pcall(storage.set, 'cm_boot', 'ON_CONNECT')
    pcall(storage.set, 'cm_last_error', '')
    hb(true)
    pcall(function()
      client:publish(C.base .. 'status/online', json.encode({ ts = os.time(), status = 'online', device_id = C.device_id, version = '1.2.0' }), 1, true)
      client:subscribe(C.base .. 'cmd', 1)
      client:subscribe(C.base .. 'history/ack', 1)
      history_retry_at = 0
      client:subscribe(C.base .. 'rpc/req/' .. C.client_id, 1)
      local flush_cnt = 0
      for _, e in ipairs(buffer) do
        client:publish(e.topic, e.payload, e.qos, e.retain)
        flush_cnt = flush_cnt + 1
        if flush_cnt >= 20 then flush_cnt = 0; os.sleep(0.02) end
      end
    end)
    buffer = {}
  end)
  client:callback_set('ON_DISCONNECT', function()
    S.connected = false
    pcall(storage.set, 'cm_last_disconnect_ts', os.time())
    pcall(storage.set, 'cm_boot', 'ON_DISCONNECT')
    hb(true)
  end)
  client:callback_set('ON_MESSAGE', function(mid, topic, payload)
    if topic == C.base .. 'history/ack' then
      local ok, msg = pcall(json.decode, payload)
      if ok and type(msg) == 'table' then
        local acked, err = history:ack(msg.batch_id, msg.stream_id)
        if acked then history_retry_at = 0 elseif err then set_err(err) end
      end
    elseif topic:match('/cmd$') then
      local ok, msg = pcall(json.decode, payload)
      if not ok or not msg then return end
      if msg.action == 'restart' then
        -- Remote daemon restart (server API). Ack first, die 2s later so the
        -- ack has time to be pumped out by client:loop() before error().
        local rid = tostring(msg.request_id or '')
        local ack_rel = (rid ~= '') and ('cmd/ack/' .. rid) or 'cmd/ack'
        do_pub(ack_rel, json.encode({
          request_id = msg.request_id, ts = os.time(),
          results = { { action = 'restart', applied = true } },
        }), 1, false)
        S.restart_at = os.time() + 2
        pcall(storage.set, 'cm_boot', 'remote_restart_pending')
        return
      end
      local items = msg.items
      if not items and msg.ga ~= nil then items = { { ga = msg.ga, value = msg.value } } end
      if not items then return end
      local results = {}
      for _, it in ipairs(items) do
        local wval = coerce_cmd_value(it.value)
        local rok, rerr = pcall(grp.write, it.ga, wval)
        local row = { ga = it.ga, applied = (rok == true), value = wval }
        if not rok then row.error = tostring(rerr) end
        table.insert(results, row)
      end
      local rid = tostring(msg.request_id or '')
      local ack_rel = (rid ~= '') and ('cmd/ack/' .. rid) or 'cmd/ack'
      do_pub(ack_rel, json.encode({ request_id = msg.request_id, results = results, ts = os.time() }), 1, false)
    elseif topic:match('/rpc/req/') then
      local ok, msg = pcall(json.decode, payload)
      if not ok or not msg then return end
      local req_id = msg.request_id or ''
      local rpc_cid = topic:match('/rpc/req/([^/]+)')
      if rpc_cid then
        pcall(publish_meta)
        do_pub('rpc/resp/' .. rpc_cid .. '/' .. req_id, json.encode({ request_id = req_id, ok = true }), 0, false)
      end
    end
  end)
  return client
end


local function find_bus_obj(event)
  local dst = event.dst or event.dstraw
  local obj = grp.find(dst)
  if obj then return obj, dst end
  if event.dstraw ~= nil and event.dstraw ~= dst then
    obj = grp.find(event.dstraw)
    if obj then return obj, event.dstraw end
  end
  if event.dst ~= nil and event.dst ~= dst then
    obj = grp.find(event.dst)
    if obj then return obj, event.dst end
  end
  return nil, dst
end

local function handle_bus_event(event, ev_type)
  if C.throttle > 0 then
    local now = os.time()
    if now ~= S.last_evt_ts then S.last_evt_ts = now; S.evt_count = 0 end
    S.evt_count = S.evt_count + 1
    if S.evt_count > C.throttle then
      S.dropped_throttle = S.dropped_throttle + 1
      return
    end
  end
  local obj, dst = find_bus_obj(event)
  if not obj then
    S.dropped_nofind = S.dropped_nofind + 1
    return
  end
  local val = event.value
  if val == nil then val = safe_getvalue(dst) end
  local ts = os.time()
  S.seq = S.seq + 1
  S.last_event_ts = ts
  local ga = obj.address or dst
  local ga_safe = tostring(ga):gsub('/', '-')
  local evt = {
    ts = ts, seq = S.seq, type = ev_type, ga = ga,
    id = obj.id, name = obj.name, datatype = obj.datatype or 0, value = val,
  }
  local saved, save_err = history:add(evt)
  if not saved then
    history_rejected = history_rejected + 1
    set_err('history: ' .. tostring(save_err))
  end
  local state = { ts = ts, value = val, datatype = obj.datatype or 0 }
  if C.batch_interval > 0 then
    table.insert(event_batch, { ga_safe = ga_safe, state = state })
    if C.batch_max_size > 0 and #event_batch >= C.batch_max_size then
      flush_batch()
    end
  else
    -- Durable history is pumped independently of live state.
    do_pub('state/ga/' .. ga_safe, json.encode(state), 1, true)
  end
end

lb:sethandler('groupwrite', function(event)
  handle_bus_event(event, 'knx.groupwrite')
end)
lb:sethandler('groupresponse', function(event)
  handle_bus_event(event, 'knx.groupresponse')
end)

S.client = setup_client()
hb(true)
pcall(function() S.client:connect(C.mqtt_host, C.mqtt_port, KEEPALIVE) end)

while true do
  local ok_iter, err_iter = pcall(function()
    if storage.get('cm_force_restart') then storage.set('cm_force_restart', nil); error('cm_force_restart') end
    -- Deferred remote restart: 'cm_force_restart' substring re-raises through outer pcall
    if S.restart_at and os.time() >= S.restart_at then error('cm_force_restart_remote') end
    hb(false)
    lb:step()
    if C.batch_interval > 0 and #event_batch > 0 then
      if (os.time() - S.last_batch_flush_ts) >= C.batch_interval then
        flush_batch()
      end
    end
    if storage.get('force_export') then
      pcall(storage.set, 'force_export', nil)
      pcall(publish_meta)
    end
    if S.connected and C.snapshot_interval > 0 then
      local now = os.time()
      if S.last_snapshot_ts == 0 then
        -- wait for first ON_CONNECT publish_meta
      elseif (now - S.last_snapshot_ts) >= C.snapshot_interval then
        pcall(publish_meta)
      end
    end
    local lok, lrc = pcall(function() return S.client:loop(100) end)
    if not lok then
      S.connected = false
      set_err('loop_ex:' .. tostring(lrc))
      S.next_reconnect_ts = os.time() + S.reconnect_delay
    elseif loop_failed(lrc) then
      S.connected = false
      set_err('loop_rc=' .. tostring(lrc))
      S.next_reconnect_ts = os.time() + S.reconnect_delay
    end
    if not S.connected then
      local now = os.time()
      if now >= S.next_reconnect_ts then
        S.reconnect_count = S.reconnect_count + 1
        pcall(storage.set, 'cm_reconnect_count', S.reconnect_count)
        pcall(storage.set, 'cm_boot', 'reconnect#' .. S.reconnect_count)
        pcall(function()
          if S.client.reconnect then
            local rc = S.client:reconnect()
            if type(rc) == 'number' and rc ~= 0 then S.client:connect(C.mqtt_host, C.mqtt_port, KEEPALIVE) end
          else
            S.client:connect(C.mqtt_host, C.mqtt_port, KEEPALIVE)
          end
        end)
        S.next_reconnect_ts = now + S.reconnect_delay
        S.reconnect_delay = math.min(S.reconnect_delay * 2, RECONNECT_MAX)
      end
    end
    if S.connected and os.time() >= history_retry_at then
      local batch = history:batch(math.max(1, math.min(100, C.batch_max_size)))
      if batch then
        do_pub('history/batch', json.encode(batch), 1, false)
        history_retry_at = os.time() + 10
      end
    end
    if S.connected and not S.meta_sent then S.meta_sent = true; pcall(publish_meta) end
    if S.connected and (os.time() - S.last_health_pub_ts) >= HEALTH_INTERVAL then
      do_pub('status/health', json.encode({
        ts = os.time(), status = 'online', version = '1.2.0',
        uptime = os.time() - S.started_ts, reconnects = S.reconnect_count, mqtt_connected = true,
        history_pending = history.pending, history_bytes = history.bytes,
        history_rejected = history_rejected, history_error = history.error,
        last_event_age = os.time() - S.last_event_ts,
        dropped_throttle = S.dropped_throttle,
        dropped_nofind = S.dropped_nofind,
        last_snapshot_ts = S.last_snapshot_ts,
        snapshot_interval = C.snapshot_interval,
        throttle = C.throttle,
        event_sleep = C.event_sleep,
      }), 1, true)
      S.last_health_pub_ts = os.time()
    end
  end)
  if not ok_iter then
    set_err(tostring(err_iter))
    if tostring(err_iter):find('cm_force_restart') then error(err_iter) end
  end
  os.sleep(C.loop_sleep)
end
