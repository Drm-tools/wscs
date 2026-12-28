-- An interactive station card. Press an arrow key to change pages.
local page = 1
local pages = { 'Dream + WSCS', 'Ginga / NCLua' }

local function draw ()
  local w, h = canvas:attrSize()
  canvas:attrColor(12, 41, 66, 255)
  canvas:drawRect('fill', 0, 0, w, h)
  canvas:attrColor(111, 233, 193, 255)
  canvas:attrFont('Sans', math.floor(h / 12))
  canvas:drawText(w / 10, h / 3, pages[page])
  canvas:attrColor('white')
  canvas:attrFont('Sans', math.floor(h / 24))
  canvas:drawText(w / 10, h / 2, 'Digital Radio Mondiale    <  >')
  canvas:flush()
end

event.register(function (e)
  if e.class == 'ncl' and e.action == 'start' then
    draw()
  elseif e.class == 'key' and e.type == 'press' and
         (e.key == 'CURSOR_LEFT' or e.key == 'CURSOR_RIGHT') then
    page = 3 - page
    draw()
  end
end)
