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
local path=os.tmpname(); os.remove(path)
collectgarbage('collect'); local before=collectgarbage('count')
local q=new_history(path,300000,134217728,encode,decode)
for i=1,300000 do assert(q:add({ts=1796490000,ga='32/1/39',datatype=14,value=12345.67,type='knx.groupwrite',name='Sample telemetry object'})) end
collectgarbage('collect')
print('300000 backlog: bytes='..q.bytes..' RAM_delta_KiB='..math.floor(collectgarbage('count')-before))
local original_stream=q.stream_id
assert(not q:add({value=1}))
assert(#q:batch(50).events==50)
q=nil; collectgarbage('collect')
q=new_history(path,300000,134217728,encode,decode)
assert(q.stream_id==original_stream)
assert(q.pending==300000 and q:batch(50).events[1].event_id=='1')
assert(ack(q, q:batch(50).batch_id) and q.pending==299950)
os.remove(path); os.remove(path..'.tmp')
