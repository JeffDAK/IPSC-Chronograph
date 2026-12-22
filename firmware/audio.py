# Microfono INMP441 por I2S y zumbador.
# El tiempo se mide contando muestras, no con el reloj del programa: asi
# redibujar la pantalla no altera los tiempos ni los splits.
import gc
import micropython
from machine import I2S, PWM, Pin

FS = 16000          # muestras por segundo
BLOQUE = 256        # 16 ms por lectura


@micropython.viper
def _buscar(datos: ptr32, ini: int, fin: int, umbral: int) -> int:
    i = ini
    while i < fin:
        v = datos[i] >> 16
        if v < 0:
            v = 0 - v
        if v >= umbral:
            return i
        i += 1
    return -1


@micropython.viper
def _pico(datos: ptr32, fin: int) -> int:
    i = 0
    m = 0
    while i < fin:
        v = datos[i] >> 16
        if v < 0:
            v = 0 - v
        if v > m:
            m = v
        i += 1
    return m


class Microfono:
    # En el RP2040, WS debe ser siempre el GPIO siguiente a SCK.
    def __init__(self, sck=10, ws=11, sd=12):
        self.pines = sck, ws, sd
        self.i2s = None
        self.buf = bytearray(BLOQUE * 4)
        self.total = 0      # muestras leidas hasta ahora

    # IMPORTANTE: el microfono debe estar parado al escribir en la flash o al
    # dormir. Ambas cosas bloquean las interrupciones y el DMA del I2S
    # escribiria fuera de su bufer.
    def arrancar(self):
        gc.collect()
        sck, ws, sd = self.pines
        self.i2s = I2S(0, sck=Pin(sck), ws=Pin(ws), sd=Pin(sd), mode=I2S.RX,
                       bits=32, format=I2S.MONO, rate=FS, ibuf=16384)
        for _ in range(20):     # 320 ms: el INMP441 tarda 256 en despertar
            self.leer()

    def parar(self):
        if self.i2s:
            self.i2s.deinit()
            self.i2s = None

    def leer(self):
        self.i2s.readinto(self.buf)     # espera a que haya un bloque
        self.total += BLOQUE

    def buscar(self, umbral, desde):
        """Indice absoluto de la primera muestra >= umbral, o -1.
        Ignora lo anterior a la muestra absoluta 'desde'."""
        base = self.total - BLOQUE
        ini = max(0, desde - base)
        if ini >= BLOQUE:
            return -1
        i = _buscar(self.buf, ini, BLOQUE, umbral)
        return -1 if i < 0 else base + i

    def pico(self):
        return _pico(self.buf, BLOQUE)


class Zumbador:
    def __init__(self, pin=15):
        self.pwm = PWM(Pin(pin))
        self.pwm.freq(2700)
        self.pwm.duty_u16(0)

    def on(self, hz):
        self.pwm.freq(hz)
        self.pwm.duty_u16(32768)

    def off(self):
        self.pwm.duty_u16(0)
