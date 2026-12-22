# OLED RGB de 1,5" 128x128 con controlador SSD1351 (SPI de 4 hilos).
import framebuf
import time
from machine import SPI, Pin


def color(r, g, b):
    c = (r & 0xF8) << 8 | (g & 0xFC) << 3 | b >> 3
    return (c & 0xFF) << 8 | c >> 8     # el SSD1351 espera primero el byte alto


NEGRO = 0
BLANCO = color(255, 255, 255)
GRIS = color(120, 120, 120)
OSCURO = color(40, 40, 48)
VERDE = color(0, 255, 80)
ROJO = color(255, 40, 30)
AMARILLO = color(255, 200, 0)
AZUL = color(0, 90, 200)

_INIT = (
    (0xFD, b'\x12'), (0xFD, b'\xB1'), (0xAE, b''), (0xB3, b'\xF1'),
    (0xCA, b'\x7F'), (0xA0, b'\x74'), (0xA1, b'\x00'), (0xA2, b'\x00'),
    (0xB5, b'\x00'), (0xAB, b'\x01'), (0xB4, b'\xA0\xB5\x55'),
    (0xC1, b'\xC8\x80\xC8'), (0xC7, b'\x0F'), (0xB1, b'\x32'),
    (0xB2, b'\xA4\x00\x00'), (0xBB, b'\x17'), (0xB6, b'\x01'),
    (0xBE, b'\x05'), (0xA6, b''),
)
#        a b c d e f g  -> bits 0..6
_SEG = (0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F)


class Pantalla(framebuf.FrameBuffer):
    def __init__(self, clk=18, din=19, cs=17, dc=20, rst=21):
        self.mem = bytearray(128 * 128 * 2)
        super().__init__(self.mem, 128, 128, framebuf.RGB565)
        self.cs = Pin(cs, Pin.OUT, value=1)
        self.dc = Pin(dc, Pin.OUT, value=0)
        self.rst = Pin(rst, Pin.OUT, value=1)
        self.spi = SPI(0, baudrate=20_000_000, polarity=0, phase=0,
                       sck=Pin(clk), mosi=Pin(din))
        for v in (1, 0, 1):
            self.rst.value(v)
            time.sleep_ms(50)
        for c, d in _INIT:
            self._cmd(c, d)
        self.fill(NEGRO)
        self.mostrar()
        self._cmd(0xAF)

    def _cmd(self, c, datos=b''):
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(bytes((c,)))
        if datos:
            self.dc.value(1)
            self.spi.write(datos)
        self.cs.value(1)

    def apagar(self):
        self._cmd(0xAE)

    def encender(self):
        # al dormir cambian los relojes: se recalcula la velocidad del SPI
        self.spi.init(baudrate=20_000_000, polarity=0, phase=0)
        self._cmd(0xAF)

    def brillo(self, n):        # 1..10
        self._cmd(0xC7, bytes((max(1, n * 15 // 10),)))

    def mostrar(self):
        self._cmd(0x15, b'\x00\x7F')
        self._cmd(0x75, b'\x00\x7F')
        self._cmd(0x5C, self.mem)

    def centro(self, s, y, c):
        self.text(s, (128 - 8 * len(s)) // 2, y, c)

    def derecha(self, s, y, c, x=126):
        self.text(s, x - 8 * len(s), y, c)

    def titulo(self, s, fondo=AZUL):
        self.fill(NEGRO)
        self.fill_rect(0, 0, 128, 14, fondo)
        self.text(s, 3, 3, BLANCO)

    def grande(self, s, y, c, h=40):
        """Numeros de 7 segmentos centrados; admite digitos y punto."""
        g = 5
        nd = len(s) - s.count('.')
        w = min(24, (124 - 8 * s.count('.')) // nd - 4)
        x = (128 - (nd * (w + 4) + 8 * s.count('.') - 4)) // 2
        m = (h - g) // 2
        for ch in s:
            if ch == '.':
                self.fill_rect(x, y + h - g, g, g, c)
                x += 8
                continue
            b = _SEG[ord(ch) - 48]
            if b & 1:
                self.fill_rect(x, y, w, g, c)
            if b & 2:
                self.fill_rect(x + w - g, y, g, m + g, c)
            if b & 4:
                self.fill_rect(x + w - g, y + m, g, h - m, c)
            if b & 8:
                self.fill_rect(x, y + h - g, w, g, c)
            if b & 16:
                self.fill_rect(x, y + m, g, h - m, c)
            if b & 32:
                self.fill_rect(x, y, g, m + g, c)
            if b & 64:
                self.fill_rect(x, y + m, w, g, c)
            x += w + 4
