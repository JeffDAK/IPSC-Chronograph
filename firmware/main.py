# Cronometro de tiro IPSC - Raspberry Pi Pico W
# Girar = moverse / cambiar.  Pulsar = aceptar.  Mantener 0,7 s = volver.
import json
import random
import time
from machine import ADC, Pin
import pantalla as P
from audio import FS, Microfono, Zumbador
from entrada import CORTO, LARGO, Perilla

# ---- Constantes que quiza quieras tocar ----
PITIDO = FS * 300 // 1000   # duracion del pitido
CIEGO = FS * 350 // 1000    # tras la salida no se detecta (oye el pitido)
CLIC = FS * 150 // 1000     # descarta el "clic" del boton al detener
MAX_TIROS = 99
MAX_HIST = 10
APAGAR = 60000              # ms sin tocar la perilla para apagar la pantalla
# Umbral por sensibilidad 1..10 (32767 = tope del microfono, 120 dB)
UMBRALES = (32000, 30000, 27000, 24000, 20000, 16000, 12000, 8000, 5000, 3000)

GIROS = ('Normal', 'Invert.')
RETARDOS = ('Aleat.', 'Fijo3s', 'Ya')
cfg = {'retardo': 0, 'par': 0, 'sens': 5, 'eco': 80, 'tono': 2700, 'brillo': 10,
       'giro': 0, 'reposo': 5, 'fin': 10}


def cargar(nombre, defecto):
    try:
        with open(nombre) as f:
            return json.load(f)
    except (OSError, ValueError):
        return defecto


def guardar(nombre, dato):
    try:
        with open(nombre, 'w') as f:
            json.dump(dato, f)
    except OSError:
        pass


def seg(ms):
    return '%d.%02d' % (ms // 1000, ms % 1000 // 10)


def split(tiros, i):
    # Se restan centesimas ya mostradas, para que los splits cuadren
    return (tiros[i] // 10 - (tiros[i - 1] // 10 if i else 0)) * 10


def umbral():
    return UMBRALES[cfg['sens'] - 1]


class Bateria:
    """En el Pico W, GP29 mide VSYS/3 solo si GP25 esta en alto (Wi-Fi sin usar)."""
    def __init__(self):
        Pin(25, Pin.OUT, value=1)
        self.adc = ADC(Pin(29))

    def voltios(self):
        s = 0
        for _ in range(16):
            s += self.adc.read_u16()
        return s / 16 * 9.9 / 65535

    def usb(self):
        return self.voltios() > 4.35

    def texto(self):
        v = self.voltios()
        if v > 4.35:
            return 'USB', P.VERDE
        v += 0.25               # caida aproximada del diodo Schottky
        return '%.1fV' % v, P.ROJO if v < 3.5 else P.BLANCO


# ---------------- Reposo ----------------
def esperar():
    """Pausa de los menus. Si nadie toca la perilla, apaga la pantalla y
    despues duerme el Pico. El toque que despierta no hace nada mas."""
    time.sleep_ms(5)
    if not cfg['reposo'] or perilla.inactiva() < APAGAR:
        return
    lcd.apagar()
    antes = perilla.estado()
    while perilla.estado() == antes:
        # Con USB no se duerme: se perderia la conexion con Thonny
        if perilla.inactiva() >= cfg['reposo'] * 60000 and not bat.usb():
            perilla.dormir(antes)
        time.sleep_ms(20)
    lcd.encender()
    perilla.tragar()


# ---------------- Serie de disparos ----------------
def dibujar_serie(tiros):
    lcd.titulo('EN MARCHA', P.ROJO)
    if cfg['par']:
        lcd.derecha('P' + seg(cfg['par'] * 100), 3, P.BLANCO)
    n = len(tiros)
    lcd.grande(seg(tiros[-1] if n else 0), 26, P.VERDE)
    lcd.text('Tiros', 4, 80, P.GRIS)
    lcd.derecha(str(n), 80, P.BLANCO)
    if n:
        lcd.text('Split', 4, 95, P.GRIS)
        lcd.derecha(seg(split(tiros, n - 1)), 95, P.AMARILLO)
        lcd.text('1er tiro', 4, 110, P.GRIS)
        lcd.derecha(seg(tiros[0]), 110, P.BLANCO)
    lcd.mostrar()


def correr():
    """Una serie. Devuelve los tiempos en ms, o None si se cancela."""
    try:
        return _correr()
    finally:
        zum.off()
        mic.parar()
        perilla.t_uso = time.ticks_ms()     # el fin automatico no toca la perilla


def _correr():
    lcd.fill(P.NEGRO)
    lcd.centro('ATENTO', 50, P.AMARILLO)
    lcd.centro('...', 66, P.AMARILLO)
    lcd.mostrar()
    espera = (random.randint(1000, 4000), 3000, 0)[cfg['retardo']]
    fin = time.ticks_add(time.ticks_ms(), espera)
    mic.arrancar()          # 0,32 s, ya incluidos en la espera
    while time.ticks_diff(fin, time.ticks_ms()) > 0:
        mic.leer()
        if perilla.apretado():
            return None

    t0 = mic.total
    zum.on(cfg['tono'])
    apagar = t0 + PITIDO
    par = t0 + cfg['par'] * FS // 10 if cfg['par'] else None
    libre = t0 + CIEGO          # no se buscan disparos antes de esta muestra
    eco = cfg['eco'] * FS // 1000
    u = umbral()
    # Fin automatico: se cuenta desde el ultimo tiro; antes del primero,
    # desde la salida o desde el par si lo hay
    limite_fin = cfg['fin'] * FS
    ultimo = par if par is not None else t0
    tiros = []
    dibujar_serie(tiros)
    while True:
        mic.leer()
        if apagar is not None and mic.total >= apagar:
            zum.off()
            apagar = None
        if par is not None and mic.total >= par:
            zum.on(cfg['tono'])
            apagar = par + PITIDO
            par = None
        i = mic.buscar(u, libre)
        if i >= 0 and len(tiros) < MAX_TIROS:
            tiros.append((i - t0) * 1000 // FS)
            libre = i + eco
            ultimo = i
            dibujar_serie(tiros)
        if perilla.apretado():
            limite = (mic.total - t0 - CLIC) * 1000 // FS
            while tiros and tiros[-1] > limite:
                tiros.pop()
            return tiros
        if limite_fin and mic.total - ultimo >= limite_fin:
            return tiros


def repasar(tiros, titulo):
    """Recorre los disparos. Devuelve CORTO o LARGO."""
    n = len(tiros)
    i = n - 1
    redibujar = True
    while True:
        g = perilla.giro()
        if g and n:
            i = max(0, min(n - 1, i + g))
            redibujar = True
        if redibujar:
            redibujar = False
            lcd.titulo(titulo)
            lcd.derecha('%d tiros' % n if n != 1 else '1 tiro', 3, P.BLANCO)
            if n:
                lcd.grande(seg(tiros[-1]), 20, P.VERDE, 36)
                lcd.text('1ro ' + seg(tiros[0]), 4, 62, P.GRIS)
                a = max(0, min(i - 1, n - 4))
                for k in range(a, min(n, a + 4)):
                    y = 75 + (k - a) * 13
                    if k == i:
                        lcd.fill_rect(0, y - 2, 128, 12, P.OSCURO)
                    c = P.BLANCO if k == i else P.GRIS
                    lcd.text('%d' % (k + 1), 2, y, c)
                    lcd.derecha(seg(tiros[k]), y, c, 74)
                    lcd.derecha(seg(split(tiros, k)), y,
                                P.AMARILLO if k == i else P.GRIS)
            else:
                lcd.centro('Sin disparos', 55, P.AMARILLO)
            lcd.mostrar()
        b = perilla.boton()
        if b:
            return b
        esperar()


def tirar():
    while True:
        lcd.titulo('LISTO')
        lcd.centro('Pulsar: iniciar', 40, P.VERDE)
        lcd.centro('Mantener: menu', 56, P.GRIS)
        lcd.text('Salida', 4, 84, P.GRIS)
        lcd.derecha(RETARDOS[cfg['retardo']], 84, P.BLANCO)
        lcd.text('Par', 4, 97, P.GRIS)
        lcd.derecha(seg(cfg['par'] * 100) if cfg['par'] else 'No', 97, P.BLANCO)
        lcd.text('Sensib.', 4, 110, P.GRIS)
        lcd.derecha(str(cfg['sens']), 110, P.BLANCO)
        lcd.mostrar()
        b = 0
        while not b:
            b = perilla.boton()
            esperar()
        if b == LARGO:
            return
        tiros = correr()
        perilla.giro()
        if tiros is None:
            continue                # cancelado: vuelve a LISTO
        if tiros:
            hist.insert(0, tiros)
            del hist[MAX_HIST:]
            guardar('hist.json', hist)
        if repasar(tiros, 'FIN') == LARGO:
            return


# ---------------- Menus ----------------
def lista(titulo, filas, sel=0):
    """filas() devuelve [(texto, valor)]. Devuelve el indice elegido o -1."""
    datos = filas()
    redibujar = True
    t = time.ticks_ms()
    while True:
        g = perilla.giro()
        if g:
            sel = max(0, min(len(datos) - 1, sel + g))
            redibujar = True
        if time.ticks_diff(time.ticks_ms(), t) > 10000:
            redibujar = True        # refresca la bateria
        if redibujar:
            redibujar = False
            t = time.ticks_ms()
            lcd.titulo(titulo)
            s, c = bat.texto()
            lcd.derecha(s, 3, c)
            a = max(0, min(sel - 3, len(datos) - 7))
            for k in range(a, min(len(datos), a + 7)):
                y = 21 + (k - a) * 15
                if k == sel:
                    lcd.fill_rect(0, y - 3, 128, 14, P.OSCURO)
                lcd.text(datos[k][0], 4, y, P.VERDE if k == sel else P.BLANCO)
                lcd.derecha(datos[k][1], y, P.AMARILLO)
            lcd.mostrar()
        b = perilla.boton()
        if b == CORTO:
            return sel
        if b == LARGO:
            return -1
        esperar()


def editar(nombre, clave, lo, hi, paso, fmt):
    v = cfg[clave]
    redibujar = True
    while True:
        g = perilla.giro()
        if g:
            v = max(lo, min(hi, v + g * paso))
            redibujar = True
            if clave == 'brillo':
                lcd.brillo(v)
            if clave == 'tono':
                zum.on(v)
                time.sleep_ms(80)
                zum.off()
        if redibujar:
            redibujar = False
            lcd.titulo(nombre)
            lcd.centro(fmt(v), 56, P.VERDE)
            lcd.fill_rect(10, 76, 108, 6, P.OSCURO)
            lcd.fill_rect(10, 76, 108 * (v - lo) // (hi - lo), 6, P.VERDE)
            lcd.centro('Pulsar: guardar', 108, P.GRIS)
            lcd.mostrar()
        b = perilla.boton()
        if b == CORTO:
            cfg[clave] = v
            guardar('cfg.json', cfg)
            return
        if b == LARGO:
            lcd.brillo(cfg['brillo'])
            return
        esperar()


def probar_mic():
    """Nivel en vivo; girar cambia la sensibilidad."""
    cuenta = maximo = n = 0
    mic.arrancar()
    libre = mic.total
    while True:
        mic.leer()
        maximo = max(maximo, mic.pico())
        i = mic.buscar(umbral(), libre)
        if i >= 0:
            cuenta += 1
            perilla.t_uso = time.ticks_ms()     # un tiro tambien es actividad
            libre = i + cfg['eco'] * FS // 1000
        g = perilla.giro()
        if g:
            cfg['sens'] = max(1, min(10, cfg['sens'] + g))
            cuenta = 0
        n += 1
        if n >= 8:
            n = 0
            lcd.titulo('PROBAR MIC')
            lcd.text('Nivel', 4, 24, P.GRIS)
            lcd.derecha('%d%%' % (maximo * 100 // 32767), 24, P.BLANCO)
            lcd.fill_rect(4, 38, 120, 14, P.OSCURO)
            lcd.fill_rect(4, 38, maximo * 120 // 32768, 14,
                          P.ROJO if maximo >= umbral() else P.VERDE)
            lcd.fill_rect(4 + umbral() * 120 // 32768, 34, 2, 22, P.AMARILLO)
            lcd.text('Sensib.', 4, 66, P.GRIS)
            lcd.derecha(str(cfg['sens']), 66, P.BLANCO)
            lcd.text('Tiros', 4, 81, P.GRIS)
            lcd.derecha(str(cuenta), 81, P.VERDE)
            lcd.centro('Girar: ajustar', 100, P.GRIS)
            lcd.centro('Pulsar: guardar', 113, P.GRIS)
            lcd.mostrar()
            maximo = maximo * 3 // 4
        if perilla.boton() or (cfg['reposo'] and perilla.inactiva() >= APAGAR):
            mic.parar()         # antes de escribir en la flash
            guardar('cfg.json', cfg)
            return


def f_par(v):
    return seg(v * 100) + ' s' if v else 'No'


def f_reposo(v):
    return '%d min' % v if v else 'No'


def f_fin(v):
    return '%d s' % v if v else 'No'


def ajustes():
    sel = 0
    while True:
        sel = lista('AJUSTES', lambda: [
            ('Salida', RETARDOS[cfg['retardo']]),
            ('Par', f_par(cfg['par'])),
            ('Sensib.', str(cfg['sens'])),
            ('Eco', '%d ms' % cfg['eco']),
            ('Tono', '%d Hz' % cfg['tono']),
            ('Brillo', str(cfg['brillo'])),
            ('Giro', GIROS[cfg['giro']]),
            ('Reposo', f_reposo(cfg['reposo'])),
            ('Fin auto', f_fin(cfg['fin'])),
            ('Volver', '')], sel)
        if sel == 0:
            editar('SALIDA', 'retardo', 0, 2, 1,
                   lambda v: ('Aleatoria 1-4 s', 'Fija 3 s', 'Inmediata')[v])
        elif sel == 1:
            editar('TIEMPO PAR', 'par', 0, 600, 1, f_par)
        elif sel == 2:
            editar('SENSIBILIDAD', 'sens', 1, 10, 1, str)
        elif sel == 3:
            editar('FILTRO DE ECO', 'eco', 40, 200, 10, lambda v: '%d ms' % v)
        elif sel == 4:
            editar('TONO', 'tono', 1500, 4500, 100, lambda v: '%d Hz' % v)
        elif sel == 5:
            editar('BRILLO', 'brillo', 1, 10, 1, str)
        elif sel == 6:
            editar('GIRO', 'giro', 0, 1, 1, lambda v: ('Normal', 'Invertido')[v])
            perilla.invertir(cfg['giro'])
        elif sel == 7:
            editar('REPOSO', 'reposo', 0, 30, 1, f_reposo)
        elif sel == 8:
            editar('FIN AUTOMATICO', 'fin', 0, 60, 1, f_fin)
        else:
            return


def historial():
    sel = 0
    while hist:
        sel = lista('HISTORIAL', lambda: [
            ('%d) %dt' % (k + 1, len(t)), seg(t[-1])) for k, t in enumerate(hist)], sel)
        if sel < 0:
            return
        if repasar(hist[sel], 'N.%d' % (sel + 1)) == LARGO:
            continue
        if lista('SERIE %d' % (sel + 1), lambda: [
                ('Volver', ''), ('Borrar', seg(hist[sel][-1]))]) == 1:
            del hist[sel]
            guardar('hist.json', hist)
            sel = max(0, min(sel, len(hist) - 1))
    lcd.titulo('HISTORIAL')
    lcd.centro('Vacio', 56, P.GRIS)
    lcd.mostrar()
    while not perilla.boton():
        esperar()


def menu():
    sel = 0
    while True:
        sel = max(0, lista('IPSC', lambda: [
            ('Tirar', ''), ('Historial', str(len(hist))),
            ('Probar mic', ''), ('Ajustes', '')], sel))
        (tirar, historial, probar_mic, ajustes)[sel]()


def iniciar():
    global lcd, zum, mic, perilla, bat, hist
    zum = Zumbador()
    lcd = P.Pantalla()
    mic = Microfono()
    perilla = Perilla()
    bat = Bateria()
    cfg.update(cargar('cfg.json', {}))
    hist = cargar('hist.json', [])
    lcd.brillo(cfg['brillo'])
    perilla.invertir(cfg['giro'])


if __name__ == '__main__':
    iniciar()
    menu()
