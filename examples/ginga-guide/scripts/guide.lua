-- A local programme guide. Times are editorial, independent of receiver time.
local shows = {
  { '08:00', 'Bom dia, bairro', 'Notícias da comunidade e previsão do tempo.' },
  { '12:30', 'Rádio na escola', 'Estudantes entrevistam os moradores da vila.' },
  { '18:00', 'Sons da praça', 'Música ao vivo com artistas da região.' }
}
local page = 1

local function draw ()
  local w, h = canvas:attrSize()
  local function line (y, size, text)
    canvas:attrFont('Sans', math.floor(math.min(w, h * 1.6) * size))
    canvas:drawText(w * 0.08, h * y, text)
  end
  local show = shows[page]
  canvas:attrColor(11, 37, 49, 255)
  canvas:drawRect('fill', 0, 0, w, h)
  canvas:attrColor(113, 226, 190, 255)
  line(0.10, 0.023, 'RÁDIO VILA    /    PROGRAMAÇÃO')
  canvas:drawRect('fill', w * 0.08, h * 0.20, w * 0.84, 2)
  line(0.30, 0.038, show[1])
  canvas:attrColor('white')
  line(0.40, 0.065, show[2])
  line(0.59, 0.030, show[3])
  canvas:attrColor(113, 226, 190, 255)
  line(0.83, 0.025, '<  Anterior       ' .. page .. ' / ' .. #shows .. '       Próximo  >')
  canvas:flush()
end

event.register(function (e)
  if e.class == 'ncl' and e.action == 'start' then
    draw()
  elseif e.class == 'key' and e.type == 'press' then
    if e.key == 'CURSOR_LEFT' then
      page = (page - 2) % #shows + 1
    elseif e.key == 'CURSOR_RIGHT' then
      page = page % #shows + 1
    else
      return
    end
    draw()
  end
end)
