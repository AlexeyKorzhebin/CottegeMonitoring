-- Exercise the resident subscription and callback without MQTT or KNX.
local subscriptions, values = {}, {}
local client = {
  subscribe = function(_, topic) subscriptions[topic] = true end,
  connect = function() return true end,
  login_set = function() end,
  loop_forever = function() end,
}
package.preload.mosquitto = function() return { new = function() return client end } end
package.preload.json = function()
  json = { pdecode = function(report) return report end }
  return json
end
log = function() end
local function record(ga, value) values[ga] = value end
grp = { update = record, checkupdate = record }

dofile('cm-client/scripts/mqtt_listen.lua')
client.ON_CONNECT(true)
local topic = 'zigbee2mqtt/AI-SRV Switcher'
assert(subscriptions[topic])
client.ON_MESSAGE(1, topic, {power=0, current=0.46, voltage=219, energy=49.39, state='ON'})
assert(values['35/1/20'] == 0 and values['35/1/21'] == 0.46)
assert(values['35/1/22'] == 219 and values['35/1/23'] == 49.39)
assert(values['32/6/6'] == true)
values = {}
client.ON_MESSAGE(2, topic, {power='unknown', voltage=-1, energy=49.40, state='unknown'})
assert(values['35/1/23'] == 49.40)
values['35/1/23'] = nil
assert(next(values) == nil)
client.ON_MESSAGE(3, topic, nil)
assert(next(values) == nil)
