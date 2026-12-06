-- Load exact candidate bytes into an allowlisted environment. No MQTT, KNX,
-- filesystem, shell, native modules, network or live credentials are available.
local f = assert(io.open(arg[1], 'rb'))
local source = f:read('*a'); f:close()
local inventory = arg[2] == 'inventory'
local subscriptions, values = {}, {}
local client = {
  subscribe = function(_, topic)
    assert(type(topic) == 'string'); subscriptions[topic] = true
  end,
  connect = function() return true end,
  login_set = function() end,
  loop_forever = function() end,
  disconnect = function() end,
  reconnect = function() return true end,
}
local env = {
  assert=assert, error=error, ipairs=ipairs, pairs=pairs, next=next,
  tonumber=tonumber, tostring=tostring, type=type, select=select,
  math=math, string=string, table=table, os={time=function() return 1000 end},
  log=function() end,
  grp={update=function(ga,v) values[ga]=v end, checkupdate=function(ga,v) values[ga]=v end},
}
env._G = env
env.require = function(name)
  if name == 'mosquitto' then return {new=function() return client end} end
  if name == 'json' then
    env.json = {pdecode=function(value) return value end}
    return env.json
  end
  error('module denied')
end
-- Bound hostile/accidentally nonterminating live versions without exposing debug.
debug.sethook(function() error('instruction limit') end, '', 1000000)
local fn
if _VERSION == 'Lua 5.1' then
  fn = assert(loadstring(source, '@resident-candidate')); setfenv(fn, env)
else
  fn = assert(load(source, '@resident-candidate', 't', env))
end
fn()
assert(type(client.ON_CONNECT) == 'function', 'missing ON_CONNECT')
client.ON_CONNECT(true)
if not inventory then
  local topic = 'zigbee2mqtt/AI-SRV Switcher'
  assert(subscriptions[topic], 'missing spaced plug subscription')
  assert(type(client.ON_MESSAGE) == 'function', 'missing ON_MESSAGE')
  client.ON_MESSAGE(1, topic, {power=0,current=0.46,voltage=219,energy=49.39,state='ON'})
  assert(values['35/1/20'] == 0 and values['35/1/21'] == 0.46, 'power/current mapping')
  assert(values['35/1/22'] == 219 and values['35/1/23'] == 49.39, 'voltage/energy mapping')
  assert(values['32/6/6'] == true, 'ON feedback')
  values = {}
  client.ON_MESSAGE(2, topic, {power='unknown',current=false,voltage=-1,energy=49.40,state='unknown'})
  assert(values['35/1/23'] == 49.40, 'valid energy lost')
  values['35/1/23'] = nil
  assert(next(values) == nil, 'invalid values written')
  client.ON_MESSAGE(3, topic, nil)
  assert(next(values) == nil, 'nil report written')
  client.ON_MESSAGE(4, topic, {state='OFF'})
  assert(values['32/6/6'] == false, 'OFF feedback')
end
debug.sethook()
if arg[2] == 'test' then return end
-- Hex avoids newline injection; Python never emits Lua diagnostics/source.
local topics = {}
for topic in pairs(subscriptions) do topics[#topics+1] = topic end
table.sort(topics)
for _, topic in ipairs(topics) do
  print((topic:gsub('.', function(c) return string.format('%02x', string.byte(c)) end)))
end
