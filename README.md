# Cronómetro IPSC con Pico W

## Conexiones

![Diagrama](diagrama.png)

### Micrófono INMP441
| INMP441 | Pico W | Pin físico |
|---|---|---|
| SCK | GP10 | 14 |
| WS | GP11 | 15 |
| SD | GP12 | 16 |
| L/R | GND | 13 |
| GND | GND | 13 |
| VDD | **3V3 OUT** | 36 |

WS tiene que ser el GPIO siguiente a SCK. Pon 100 nF entre VDD y GND, junto al micrófono, y cables cortos.

### Zumbador
Piezo **pasivo** entre GP15 (pin 20) y GND, con 100 Ω en serie. Para oírlo con orejeras, usa un
transistor: GP15 → 1 kΩ → base de un 2N2222; emisor a GND; piezo entre VSYS y colector, con 1 kΩ en
paralelo al piezo. Si es un zumbador magnético, cambia esa resistencia por un diodo (cátodo a VSYS).

### OLED y encoder
| Señal | Pico W | Pin físico |
|---|---|---|
| OLED DIN / CLK / CS | GP19 / GP18 / GP17 | 25 / 24 / 22 |
| OLED DC / RST | GP20 / GP21 | 26 / 27 |
| OLED VCC | 3V3 OUT | 36 |
| Encoder CLK / DT / SW | GP2 / GP3 / GP4 | 4 / 5 / 6 |
| Encoder + | 3V3 OUT | 36 |
| OLED GND, encoder GND | GND | 38 (o cualquier GND) |

### Alimentación
```
Batería + ── B+ [TP4056] OUT+ ── interruptor ──►|── VSYS (pin 39)
Batería − ── B−          OUT− ──────────────────── GND  (pin 38)
                                      Schottky 1N5817 (raya hacia VSYS)

3V3 OUT (pin 36) ── OLED VCC, INMP441 VDD, encoder +
```
- **El INMP441 no va a la batería.** Su máximo absoluto es 3,63 V y la batería cargada da 4,2 V.
- **No omitas el diodo.** Sin él, al conectar el USB del Pico entran casi 5 V a la batería sin control de carga.
- Usa el TP4056 **con protección** (el de bornes B+/B− y OUT+/OUT− separados). Carga con el interruptor apagado.
- El TP4056 suele venir a 1 A: la batería debe admitirlo (1000 mAh o más) o hay que cambiar su resistencia RPROG.

## Instalación
1. Mantén BOOTSEL, conecta el Pico por USB y copia el `.uf2` de MicroPython para **Pico W** (micropython.org/download/RPI_PICO_W).
2. En Thonny, elige el intérprete "MicroPython (Raspberry Pi Pico)".
3. Sube al Pico los cuatro archivos de `firmware/`: `main.py`, `audio.py`, `entrada.py`, `pantalla.py`.
4. Reinicia; arranca solo.

## Uso
Girar = moverse. Pulsar = aceptar. Mantener 0,7 s = volver.

- **Tirar**: pulsa para iniciar; "ATENTO", espera y pitido. Pulsa para detener. Gira para ver cada tiro y su split.
- **Historial**: las últimas 10 series, guardadas en memoria. Para borrar una: ábrela, pulsa y elige "Borrar".
- **Probar mic**: nivel en vivo; gira para ajustar la sensibilidad. La marca amarilla es el umbral.
- **Ajustes**: salida (aleatoria 1-4 s, fija 3 s, inmediata), par, sensibilidad, eco, tono, brillo, giro, reposo, fin automático.

### Fin automático
La serie termina sola tras 10 s sin tiros (ajustable de 1 a 60 s, o "No"). Antes del primer tiro se cuenta
desde el pitido de salida, o desde el de par si está activo. El tiempo de la serie sigue siendo el del último tiro.
Ponlo más largo que tu pausa mayor entre tiros (recargas, desplazamientos).

### Reposo automático
Tras 1 minuto sin tocar la perilla se apaga la pantalla; tras 5 (ajustable de 1 a 30) se duerme el Pico.
Gira o pulsa para despertarlo: ese primer toque no hace nada más. "No" desactiva ambas cosas.
Nunca se apaga durante la espera ni en una serie. Con USB conectado solo se apaga la pantalla.
Para guardarlo mucho tiempo usa el interruptor: dormido sigue gastando un poco.

## Calibración en el campo
1. En "Probar mic", dispara: cada tiro debe sumar exactamente 1.
2. Si no cuenta, sube la sensibilidad. Si cuenta a los vecinos, bájala.
3. Si un tiro cuenta doble (campo techado), sube "Eco". Debe quedar por debajo de tu split más rápido.
4. Haz una serie con par y sin disparar: si el pitido de par cuenta como tiro, baja la sensibilidad o aleja el zumbador del micrófono.

No se detectan tiros en los primeros 0,35 s, para no contar el pitido de salida.

Si el menú gira al revés, cambia **Ajustes → Giro** a "Invertido".

## Pruebas en la PC
`pip install pillow` y `python pruebas/simular.py`. Simula el hardware; no sustituye la prueba real.
