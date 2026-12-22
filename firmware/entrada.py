# Encoder rotativo con pulsador.
import time
from machine import Pin, disable_irq, enable_irq, lightsleep, mem32

_PASO = (0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0)
CORTO = 1
LARGO = 2

# Registros del RP2040 (IO_BANK0) para despertar por GPIO 0..7. MicroPython
# no los configura con Pin.irq().
_INTR0 = 0x400140F0
_DORMANT_WAKE_INTE0 = 0x40014160


class Perilla:
    def __init__(self, clk=2, dt=3, sw=4):
        self.a = Pin(clk, Pin.IN, Pin.PULL_UP)
        self.b = Pin(dt, Pin.IN, Pin.PULL_UP)
        self.sw = Pin(sw, Pin.IN, Pin.PULL_UP)
        self.signo = 1
        # flancos de subida y bajada de los tres pines (GPIO 0..7)
        self.flancos = 0xC << 4 * clk | 0xC << 4 * dt | 0xC << 4 * sw
        self.q = 0
        self.prev = self.a.value() << 1 | self.b.value()
        modo = Pin.IRQ_RISING | Pin.IRQ_FALLING
        self.a.irq(self._irq, modo, hard=True)
        self.b.irq(self._irq, modo, hard=True)
        self.abajo = False
        self.t_cambio = self.t_abajo = self.t_uso = time.ticks_ms()
        self.consumido = False

    def invertir(self, si):
        self.signo = -1 if si else 1

    def _irq(self, pin):
        s = self.a.value() << 1 | self.b.value()
        self.q += _PASO[self.prev << 2 | s]
        self.prev = s

    def giro(self):
        """Clics girados desde la ultima consulta (con signo)."""
        e = disable_irq()
        n = (self.q + 2) // 4
        self.q -= 4 * n
        enable_irq(e)
        if n:
            self.t_uso = time.ticks_ms()
        return n * self.signo

    # ---- Reposo ----
    def inactiva(self):
        """Milisegundos desde el ultimo uso."""
        return time.ticks_diff(time.ticks_ms(), self.t_uso)

    def estado(self):
        return self.q, self.a.value(), self.b.value(), self.sw.value()

    def dormir(self, antes):
        """Para el Pico hasta que cambie un pin de la perilla. Puede volver
        antes de tiempo: quien llama compara estado()."""
        mem32[_INTR0] = self.flancos            # borra flancos anteriores
        mem32[_DORMANT_WAKE_INTE0] = self.flancos
        if self.estado() == antes:
            lightsleep()
        mem32[_DORMANT_WAKE_INTE0] = 0

    def tragar(self):
        """Descarta el toque que desperto: espera a soltar y quedar quieta."""
        antes = self.estado()
        t = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t) < 200:
            time.sleep_ms(5)
            ahora = self.estado()
            if ahora != antes or not ahora[3]:
                antes = ahora
                t = time.ticks_ms()
        e = disable_irq()
        if self.a.value() and self.b.value():
            self.q = 0          # en reposo entre dos clics: resincroniza
            self.prev = 3
        enable_irq(e)
        self.giro()
        self.abajo = False
        self.t_cambio = self.t_uso = time.ticks_ms()

    def _actualizar(self):
        """True justo cuando el pulsador baja."""
        ahora = time.ticks_ms()
        crudo = self.sw.value() == 0
        if crudo == self.abajo:
            self.t_cambio = ahora
        elif time.ticks_diff(ahora, self.t_cambio) >= 20:
            self.abajo = crudo
            self.t_cambio = self.t_uso = ahora
            if crudo:
                self.t_abajo = ahora
                return True
        return False

    def apretado(self):
        """Respuesta inmediata al apretar; no genera luego CORTO ni LARGO."""
        if self._actualizar():
            self.consumido = True
            return True
        return False

    def boton(self):
        """CORTO al soltar, LARGO a los 0,7 s de mantener, 0 si nada."""
        antes = self.abajo
        self._actualizar()
        if self.abajo:
            if not antes:
                self.consumido = False
            elif not self.consumido and time.ticks_diff(time.ticks_ms(), self.t_abajo) > 700:
                self.consumido = True
                return LARGO
        elif antes and not self.consumido:
            return CORTO
        return 0
