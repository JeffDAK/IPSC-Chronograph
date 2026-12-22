"""Ejecuta el firmware en la PC con hardware simulado (requiere pillow).
Comprueba deteccion y menus, y guarda capturas de pantalla en capturas/."""
import array, builtins, math, os, random, sys, tempfile, time, types
from PIL import Image, ImageDraw, ImageFont
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, '..', 'firmware'))
sys.dont_write_bytecode = True
os.makedirs(os.path.join(AQUI, 'capturas'), exist_ok=True)
os.chdir(tempfile.mkdtemp())

reloj = [0.0]                       # segundos simulados
eventos = []                        # (instante, funcion)
def avanzar(s):
    reloj[0] += s
    while eventos and eventos[0][0] <= reloj[0]:
        eventos.pop(0)[1]()
time.ticks_ms = lambda: int(reloj[0] * 1000)
time.ticks_diff = lambda a, b: a - b
time.ticks_add = lambda a, b: a + b
time.sleep_ms = lambda n: avanzar(n / 1000)

mp = types.ModuleType('micropython'); builtins.ptr32 = int
mp.viper = lambda f: lambda b, *a: f(memoryview(b).cast('i'), *a)   # ptr32 = enteros de 32 bits
sys.modules['micropython'] = mp

niveles = {}
class Pin:
    IN = OUT = PULL_UP = IRQ_RISING = IRQ_FALLING = 1
    irqs = {}
    def __init__(s, n, *a, **k): s.n = n
    def value(s, v=None): return niveles.get(s.n, 1)
    def irq(s, f, *a, **k): Pin.irqs[s.n] = f
def nivel(n, v):
    niveles[n] = v
    if n in Pin.irqs: Pin.irqs[n](None)

pitidos = []
class PWM:
    def __init__(s, p): pass
    def freq(s, f): pass
    def duty_u16(s, d): pitidos.append((reloj[0], d))
panel = []
class SPI:
    def __init__(s, *a, **k): pass
    def init(s, **k): pass
    def write(s, b):
        if b in (b'\xAE', b'\xAF'): panel.append((reloj[0], b == b'\xAF'))
        if len(b) == 32768: avanzar(0.030)      # pantalla lenta a proposito
class ADC:
    def __init__(s, p): pass
    v = 3.7
    def read_u16(s): return int(ADC.v / 9.9 * 65535)

fuente = []                         # disparos: (instante absoluto, amplitud)
def audio(t):
    v = random.gauss(0, 60)
    for t1, a in fuente:
        d = t - t1
        if 0 <= d < .3:             # impulso saturado + cola de reverberacion
            v += a * math.exp(-d / .012) * math.cos(2 * math.pi * 900 * d)
    return max(-32768, min(32767, int(v))) << 16
class I2S:
    RX = MONO = 1
    activo = False
    def __init__(s, *a, **k): s.leidas = reloj[0]; I2S.activo = True
    def deinit(s): I2S.activo = False
    def readinto(s, b):
        n = len(b) // 4
        s.leidas = max(s.leidas, reloj[0] - 2048 / 16000)   # anillo de 128 ms
        fin = s.leidas + n / 16000
        if fin > reloj[0]: avanzar(fin - reloj[0])
        b[:] = array.array('i', [audio(s.leidas + i / 16000) for i in range(n)]).tobytes()
        s.leidas = fin
m = types.ModuleType('machine')
m.Pin, m.PWM, m.SPI, m.ADC, m.I2S = Pin, PWM, SPI, ADC, I2S
m.disable_irq = lambda: 0; m.enable_irq = lambda e: None
dormidas = []
mem = {}
class Mem:
    def __setitem__(s, k, v): mem[k] = v
m.mem32 = Mem()
def lightsleep():
    assert not I2S.activo, 'dormir con el microfono activo'
    assert mem[0x40014160] == 0xCCC00
    a = reloj[0]
    if eventos: avanzar(max(0, eventos[0][0] - a) + 1e-6)
    else: raise RuntimeError('dormido para siempre')
    dormidas.append((a, reloj[0]))
m.lightsleep = lightsleep
sys.modules['machine'] = m

fnt = ImageFont.load_default(size=10)
def rgb(c):
    c = (c & 255) << 8 | c >> 8
    return (c >> 8 & 0xF8, c >> 3 & 0xFC, c << 3 & 0xF8)
class FB:
    def __init__(s, mem, w, h, f): s.im = Image.new('RGB', (w, h)); s.d = ImageDraw.Draw(s.im)
    def fill(s, c): s.d.rectangle((0, 0, 127, 127), fill=rgb(c))
    def fill_rect(s, x, y, w, h, c):
        if w > 0 and h > 0: s.d.rectangle((x, y, x + w - 1, y + h - 1), fill=rgb(c))
    def text(s, t, x, y, c):
        assert t.isascii() and x >= 0 and x + 8 * len(t) <= 128 and y + 8 <= 128, ('se sale', t, x, y)
        for i, ch in enumerate(t): s.d.text((x + i * 8 + 1, y - 2), ch, fill=rgb(c), font=fnt)
f = types.ModuleType('framebuf'); f.FrameBuffer = FB; f.RGB565 = 1
sys.modules['framebuf'] = f

import main as M
_guardar = M.guardar
def guardar(*a):
    assert not I2S.activo, 'escritura en flash con el microfono activo'
    _guardar(*a)
M.guardar = guardar
M.iniciar()
def captura(n): M.lcd.im.resize((384, 384), 0).save(os.path.join(AQUI, 'capturas', n + '.png'))
def pulsar(t, dur=.1): return [(t, lambda: niveles.update({4: 0})), (t + dur, lambda: niveles.update({4: 1}))]
def programar(*l): eventos.extend(l); eventos.sort(key=lambda e: e[0])
def girar(t, n):
    sec = [(0, 1), (0, 0), (1, 0), (1, 1)] if n > 0 else [(1, 0), (0, 0), (0, 1), (1, 1)]
    l = []
    for _ in range(abs(n)):
        for a, b in sec:
            def ev(a=a, b=b):
                if niveles.get(2, 1) != a: nivel(2, a)
                if niveles.get(3, 1) != b: nivel(3, b)
            l.append((t, ev)); t += .004
    return l

def serie(tiempos, clic=True, fin=None):
    """Espera al pitido real y entonces coloca los disparos."""
    fuente.clear(); eventos.clear(); pitidos.clear()
    original = M.zum.on
    def on(hz):
        original(hz)
        M.zum.on = original
        t = reloj[0]
        fuente.extend((t + x, 60000) for x in tiempos)
        s = t + (fin or (tiempos[-1] if tiempos else 0) + 1)
        if clic: fuente.append((s - .005, 40000))
        programar(*pulsar(s))
    M.zum.on = on
    r = M.correr(); avanzar(.3); M.perilla.boton(); M.perilla.boton(); avanzar(.05); M.perilla.boton()
    return r

def comprobar(nombre, obtenido, esperado):
    e = [abs(a - b * 1000) for a, b in zip(obtenido, esperado)]
    ok = len(obtenido) == len(esperado) and max(e, default=0) <= 3
    print('OK ' if ok else 'MAL', nombre, obtenido, 'error max %.1f ms' % max(e, default=0))
    assert ok

random.seed(1)
T = [1.32, 1.51, 2.40, 2.55, 3.70, 3.86]
r = serie(T); comprobar('6 tiros + clic del boton', r, T); captura('en_marcha')
comprobar('rapidos 0,10 s', serie([.9, 1.0, 1.1, 1.2, 1.3]), [.9, 1.0, 1.1, 1.2, 1.3])
comprobar('sin tiros', serie([], fin=1.5), [])
M.cfg['par'] = 15
T2 = [1.2, 1.55, 1.9]                       # uno suena durante el pitido de par
comprobar('con par 1,5 s', serie(T2), T2)
on = [t for t, d in pitidos if d]; assert len(on) == 2 and abs(on[1] - on[0] - 1.5) < .03, on
print('OK  pitido de par a los %.3f s' % (on[1] - on[0]))
for k, esp in ((1, 3.0), (2, 0)):
    M.cfg['retardo'] = k; a = reloj[0]; serie([], fin=.5)
    print('OK  salida', M.RETARDOS[k], '%.2f s' % (pitidos[0][0] - a)); assert abs(pitidos[0][0] - a - esp) < (.1 if esp else .4)
M.cfg.update(retardo=0, par=0)
fuente.clear(); eventos.clear(); programar(*pulsar(reloj[0] + .6)); assert M.correr() is None; print('OK  cancelar en espera')
avanzar(.3); [M.perilla.boton() or avanzar(.03) for _ in range(4)]

# Un contacto falso de 10 ms (vibracion) no debe detener la serie
M.cfg['retardo'] = 2
for k in range(20):
    fuente.clear(); eventos.clear(); a = reloj[0]
    programar(*pulsar(a + .6 + k * .001, .010), *pulsar(a + 2)); M.correr()
    assert reloj[0] - a > 1.9, 'un contacto falso detuvo la serie'
    avanzar(.3); [M.perilla.boton() or avanzar(.03) for _ in range(4)]
M.cfg['retardo'] = 0; print('OK  contacto falso del boton ignorado')

# Repaso, menus y edicion con la perilla
def en(t, *l): eventos.clear(); programar(*l)
t = reloj[0]; en(0, *girar(t + .2, -2), (t + .8, lambda: captura('repaso')), *pulsar(t + 1))
assert M.repasar(r, 'FIN') == 1
t = reloj[0]; en(0, *pulsar(t + .2, 1)); assert M.repasar(r, 'FIN') == 2; avanzar(1); M.perilla.boton(); avanzar(.05); M.perilla.boton()
t = reloj[0]; en(0, *girar(t + .2, 7), *girar(t + 1, -2), *pulsar(t + 1.5))
M.editar('TIEMPO PAR', 'par', 0, 600, 1, M.f_par); assert M.cfg['par'] == 5, M.cfg
assert M.cargar('cfg.json', {})['par'] == 5; M.cfg['par'] = 0; print('OK  giro, pulsar, mantener y guardar')
t = reloj[0]; fuente[:] = [(t + .5, 60000), (t + .9, 60000)]
en(0, (t + 1.0, lambda: captura('probar_mic')), *pulsar(t + 1.2)); M.probar_mic()
M.hist[:] = [r, T2 and [1200, 1550, 1900]]
class Fin(Exception): pass
def corta(n):
    def g(): captura(n); raise Fin
    return g
for n, fn in (('menu', M.menu), ('ajustes', M.ajustes), ('historial', M.historial), ('listo', M.tirar)):
    t = reloj[0]; en(0, (t + .3, corta(n)))
    try: fn()
    except Fin: pass
M.dibujar_serie([123450]); M.dibujar_serie([999990] * 99)
# Ajustes -> Giro -> Invertido -> Volver, y al reiniciar se conserva
t = reloj[0]
en(0, *girar(t + .2, 6), (t + .5, lambda: captura('ajustes_giro')), *pulsar(t + .6),
   *girar(t + 1, 1), *pulsar(t + 1.4),          # elige Invertido
   *girar(t + 2, -3), *pulsar(t + 2.4))         # ya invertido: -3 baja a Volver
M.ajustes(); assert M.cfg['giro'] == 1
M.cfg['giro'] = 0; M.iniciar(); assert M.cfg['giro'] == 1 and M.perilla.signo == -1
M.cfg['giro'] = 0; M.perilla.invertir(0); print('OK  giro invertido, aplicado y guardado')
# Reposo: pantalla a 1 min, dormir a 5; el toque que despierta no actua
def reposo(nombre, toque, tras, duerme=True):
    M.perilla.t_uso = int(reloj[0] * 1000); panel.clear(); dormidas.clear(); t = reloj[0]
    en(0, *toque(t + tras), *pulsar(t + tras + 1.5))
    sel = M.lista('IPSC', lambda: [('a', ''), ('b', ''), ('c', '')], 1)
    assert sel == 1 and abs(reloj[0] - t - tras - 1.6) < .1, (sel, reloj[0] - t)
    assert [v for _, v in panel] == [False, True] and abs(panel[0][0] - t - 60) < .2, panel
    assert bool(dormidas) == duerme
    if duerme: assert abs(dormidas[0][0] - t - 300) < .2, dormidas
    print('OK  reposo:', nombre)
reposo('pantalla apagada, despierta al girar', lambda t: girar(t, 1), 100, False)
reposo('dormido, despierta al girar', lambda t: girar(t, 2), 900)
reposo('dormido, despierta al pulsar', lambda t: pulsar(t), 900)
reposo('dormido, pulsacion larga', lambda t: pulsar(t, 1), 900)
ADC.v = 4.7; reposo('con USB no duerme', lambda t: pulsar(t), 900, False); ADC.v = 3.7
M.cfg['reposo'] = 0; panel.clear(); t = reloj[0]; en(0, *pulsar(t + 900)); M.lista('x', lambda: [('a', '')]); assert not panel
M.cfg['reposo'] = 5; print('OK  reposo desactivado')
M.perilla.t_uso = int(reloj[0] * 1000); fuente.clear(); panel.clear()
base = M.zum.on; dur = reloj[0]
def on(hz): base(hz); programar(*pulsar(reloj[0] + 400))
M.zum.on = on; eventos.clear(); M.cfg['fin'] = 0
_leer = M.mic.leer
def leer():             # serie de 400 s sin sintetizar audio
    avanzar(.016); M.mic.total += 256
M.mic.leer = leer; M.correr(); del M.mic.leer, M.zum.on
assert not panel; print('OK  no se apaga durante una serie de 400 s, con fin en No')
M.cfg['fin'] = 10
avanzar(.3); [M.perilla.boton() or avanzar(.03) for _ in range(4)]
t = reloj[0]; eventos.clear(); M.mic.leer = leer; M.probar_mic(); del M.mic.leer
assert 50 < reloj[0] - t < 62; print('OK  Probar mic se cierra tras 1 min')
M.perilla.t_uso = int(reloj[0] * 1000)
# Fin automatico
def auto(tiempos, fin, par=0):
    M.cfg.update(retardo=2, par=par, fin=fin)
    fuente.clear(); eventos.clear(); ini = []; base = M.zum.on
    def on(hz):
        base(hz)
        if not ini:
            ini.append(reloj[0]); fuente.extend((reloj[0] + x, 60000) for x in tiempos)
    M.zum.on = on; r = M.correr(); del M.zum.on
    assert M.perilla.inactiva() < 50
    return r, reloj[0] - ini[0]
for tiempos, fin, par, dura in (([1.2, 1.5], 3, 0, 4.5), ([1, 3.8], 3, 0, 6.8), ([], 3, 0, 3), ([], 3, 40, 7), ([1.0], 10, 0, 11)):
    r2, d = auto(tiempos, fin, par); comprobar('fin auto %d s' % fin, r2, tiempos); assert abs(d - dura) < .06, (d, dura)
M.cfg.update(retardo=0, par=0, fin=10)
# Borrar una serie concreta del historial
A, B, C = [1000], [2000], [3000]
def borrar(ini, giro_opcion, esperado):
    M.hist[:] = ini; M.guardar('hist.json', M.hist); t = reloj[0]
    en(0, *girar(t + .2, 1), *pulsar(t + .5), *pulsar(t + 1),     # segunda serie -> opciones
       *girar(t + 1.4, giro_opcion), (t + 1.6, lambda: captura('borrar')), *pulsar(t + 1.7), *pulsar(t + 2.5, 1))
    M.historial(); avanzar(.5); [M.perilla.boton() or avanzar(.03) for _ in range(4)]     # soltar
    assert M.hist == esperado == M.cargar('hist.json', None), M.hist
borrar([A, B, C], 1, [A, C]); borrar([A, B], 1, [A]); borrar([A], 1, []); borrar([A, B, C], 0, [A, B, C])
print('OK  borrar la elegida, la ultima, la unica; Volver no borra')
# Flujo completo: LISTO -> serie -> FIN -> mantener -> menu
M.hist.clear(); M.cfg['retardo'] = 2; fuente.clear(); t = reloj[0]
fuente.append((t + 2, 60000)); en(0, *pulsar(t + .3), *pulsar(t + 3), *pulsar(t + 4, 1)); M.tirar()
assert len(M.hist) == 1 and len(M.hist[0]) == 1; print('OK  flujo completo e historial')
nom = ['menu', 'listo', 'en_marcha', 'repaso', 'probar_mic', 'ajustes', 'historial', 'borrar']
h = Image.new('RGB', (4 * 264, 2 * 264), 'gray')
for i, n in enumerate(nom):
    h.paste(Image.open(os.path.join(AQUI, 'capturas', n + '.png')).resize((256, 256)), (4 + i % 4 * 264, 4 + i // 4 * 264))
h.save(os.path.join(AQUI, 'capturas', 'todas.png'))
