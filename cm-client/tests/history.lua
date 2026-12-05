local source = assert(io.open('cm-client/daemon/daemon.lua')):read('*a')
local block = assert(source:match('%-%- BEGIN DURABLE HISTORY\n(.-)%-%- END DURABLE HISTORY'))
local compile = loadstring or load
local new_history = assert(compile(block .. '\nreturn new_history'))()
-- Test-only codec; journal production uses json.
local function encode(v)
  if type(v) == 'table' then
    local parts = {}
    for k, item in pairs(v) do parts[#parts + 1] = '[' .. encode(k) .. ']=' .. encode(item) end
    return '{' .. table.concat(parts, ',') .. '}'
  elseif type(v) == 'string' then return string.format('%q', v)
  else return tostring(v) end
end
local function decode(s) return assert(compile('return ' .. s))() end
local function ack(q, id) return q:ack(id, q.stream_id) end
local path = os.tmpname()
os.remove(path)
local function open(count, bytes) return new_history(path, count or 10, bytes or 4096, encode, decode) end
local q = open()
local original_stream = q.stream_id
assert(type(original_stream) == 'string' and #original_stream == 32)
assert(q:add({ ga = '1/1/1', value = false, ts = 1 }))
assert(q:add({ ga = '2/2/2', value = 42, ts = 2 }))
local batch = q:batch(1)
assert(batch.events[1].value == false)
assert(q:batch(10) == batch) -- no ACK: retry same immutable batch
assert(not ack(q, 'wrong'))
assert(not q:ack(batch.batch_id, 'wrong-stream'))
assert(not q:ack(batch.batch_id))
q = open() -- disconnect/restart before ACK: everything survives
assert(q.pending == 2 and q:batch(1).events[1].event_id == '1')
batch = q:batch(1)
assert(ack(q, batch.batch_id))
q = open() -- committed ACK survives restart
assert(q.pending == 1 and q:batch(1).events[1].event_id == '2')
assert(ack(q, q:batch(10).batch_id))
assert(q:add({ ga = '3/3/3', value = 3 }))
assert(q:batch(1).events[1].event_id == '3') -- never reuse IDs after draining
q = open(1)
assert(not q:add({ value = 4 })) -- bounded queue preserves oldest
assert(q.pending == 1 and q:batch(1).events[1].event_id == '3')
assert(ack(q, q:batch(10).batch_id))
for i = 1, 100 do
  assert(q:add({ value = i }))
  assert(ack(q, q:batch(1).batch_id))
end
assert(q.bytes <= 4096) -- compaction keeps disk bounded and sequence persists
q = open()
assert(q.seq == 103 and q.pending == 0 and q.stream_id == original_stream)
-- Byte-full queue still has reserved room to persist its ACK and drain.
local cap_path = os.tmpname(); os.remove(cap_path)
local cap = new_history(cap_path, 100, 4096, encode, decode)
while cap:add({value=string.rep('x', 300)}) do end
assert(cap.pending > 0 and cap.bytes <= 4096)
assert(ack(cap, cap:batch(100).batch_id) and cap.pending == 0)
os.remove(cap_path); os.remove(cap_path .. '.tmp')
local bad = new_history('/nonexistent/cm/history', 10, 4096, encode, decode)
assert(not bad:add({ value = 1 }) and bad.pending == 0)
local f = assert(io.open(path, 'a')); f:write('partial-corrupt'); f:close()
q = open()
assert(q.error == '' and q.torn_tail and q:add({ value = 1 }))
-- ACK write failure must retain queue/inflight for retry.
local inflight = q:batch(1)
local real_open = io.open
io.open = function(name, mode)
  if name == path and mode == 'a' then return nil, 'injected disk failure' end
  return real_open(name, mode)
end
assert(not ack(q, inflight.batch_id) and q.pending == 1)
io.open = real_open
assert(ack(q, inflight.batch_id))
assert(q:add({ value = 2 }))
inflight = q:batch(1)
f = assert(io.open(path, 'a')); f:write('{["ack"]='); f:close()
q = open()
assert(q.torn_tail and q.pending == 1 and q:batch(1).batch_id == inflight.batch_id)
assert(ack(q, inflight.batch_id))
-- Complete record lacking newline is also repaired before next append.
f = assert(io.open(path, 'a')); f:write(encode({checkpoint=q.seq})); f:close()
q = open()
assert(q.torn_tail and q:add({value=3}))
q = open()
assert(q.pending == 1)
-- Malformed completed record must never be silently discarded, even at EOF.
f = assert(io.open(path, 'a')); f:write('invalid-complete-record\n'); f:close()
q = open()
assert(q.error ~= '' and not q:batch(1) and not q:add({value=4}))
os.remove(path); os.remove(path .. '.tmp')
q = open()
assert(q.stream_id ~= original_stream and q.seq == 0)
local recreated_stream = q.stream_id
q = open()
assert(q.stream_id == recreated_stream)
-- Stream-less nonempty legacy spool must fail visibly without changing it.
os.remove(path)
local legacy = encode({event={event_id='7',ga='1/1/1',value=4}})..'\n'
f = assert(io.open(path, 'w')); f:write(legacy); f:close()
q = open()
assert(q.error:find('legacy') and not q:batch(1) and not q:add({value=5}))
f = assert(io.open(path, 'r')); assert(f:read('*a') == legacy); f:close()
-- Checkpoint-only legacy state is likewise protected.
f = assert(io.open(path, 'w')); f:write(encode({checkpoint=7})..'\n'); f:close()
q = open()
assert(q.error:find('legacy') and not q.stream_id)
os.remove(path)
f = assert(io.open(path, 'w')); f:close() -- genuinely empty file is new state
q = open()
assert(q.error == '' and q.stream_id and q:add({value=1}))
os.remove(path); os.remove(path .. '.tmp')
print('durable history: offline/restart/retry/ACK/bounds/write failure/corruption passed')
