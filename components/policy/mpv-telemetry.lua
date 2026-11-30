-- Only dimensions/playback state and process identity; no filenames or URLs.
local utils = require 'mp.utils'
local pid = utils.getpid()
local runtime = os.getenv('XDG_RUNTIME_DIR')
if not runtime then return end
local path = runtime .. '/optimus-media-' .. pid .. '.json'
local start = nil
local stat = io.open('/proc/self/stat', 'r')
if stat then
    local rest = stat:read('*a'):match('^.-%) (.*)')
    stat:close()
    local fields = {}
    for field in rest:gmatch('%S+') do fields[#fields + 1] = field end
    start = fields[20]
end
local function report()
    if not start then return end
    local value = {pid = pid, start = start, updated_at = os.time(),
        playing = not mp.get_property_bool('pause', false) and not mp.get_property_bool('idle-active', true),
        width = mp.get_property_number('video-params/w', 0),
        height = mp.get_property_number('video-params/h', 0),
        decoder = mp.get_property('hwdec-current', 'unknown')}
    local file = io.open(path .. '.tmp', 'w')
    if file then file:write(utils.format_json(value)); file:close(); os.rename(path .. '.tmp', path) end
end
mp.add_periodic_timer(2, report)
mp.register_event('file-loaded', report)
mp.register_event('shutdown', function() os.remove(path); os.remove(path .. '.tmp') end)
