# AegisSIM on Velxio (3 Pico boards, MicroPython)

Velxio's documentation says it supports multiple boards on one canvas, MicroPython on the Pico,
and wiring a UART TX pin on one board to an RX pin on another. I have NOT run this project in
Velxio myself, so the menu names below may differ slightly. Watch for the "if" notes.

## Files
| Board on the canvas | Code to paste (file name `main.py`) |
|---|---|
| Pico #1 "Controller" | `controller/main.py` |
| Pico #2 "TPM" | `tpm_device/main.py` |
| Pico #3 "SIM" | `sim_device/main.py` |

## Steps
1. Open https://velxio.dev (or your self-hosted copy).
2. Add **three Raspberry Pi Pico** boards to the canvas from the component picker.
3. For each board, set the language to **MicroPython** and put the matching code in a file named `main.py`
   (each board has its own editor / file group).
4. Add parts and wire them (tables below).
5. Press **Play**. Each board has its own Serial Monitor. The Controller's is the main one.

## Wiring

### Between boards (TX crosses to RX, 2 wires each)
| From | To |
|---|---|
| Controller GP0 | TPM GP1 |
| Controller GP1 | TPM GP0 |
| Controller GP4 | SIM GP1 |
| Controller GP5 | SIM GP0 |

### Controller
| Part | Pin |
|---|---|
| Red LED (locked) | GP14 (through a 330 ohm resistor, other end to GND) |
| Green LED (unlocked) | GP15 (same) |
| Yellow LED (freeze) | GP13 (same) |
| Blue LED (alert / PIN wait) | GP12 (same) |
| Button Login | GP16 to GND |
| Button Zone | GP19 to GND |
| Button ReplSIM | GP20 to GND |
| Button NotMe | GP21 to GND |

### TPM board
| Part | Pin |
|---|---|
| Button Spyware | GP16 to GND |
| Button Swap phone (A / B chip) | GP17 to GND |

### SIM board
| Part | Pin |
|---|---|
| Button Master PIN | GP22 to GND |

## Demo order
1. Press **Login** on the Controller: green LED on.
2. **Spyware** on the TPM board: the Controller locks (TAMPERED). Press it again, then Login.
3. **Swap** on the TPM board, then Login on the Controller: a PIN is needed. Press **PIN** on the SIM board within 10 s.
4. Stop the TPM or SIM board (or remove a UART wire): the Controller locks.
5. **Zone** on the Controller: after the next ping, a PIN is needed.
6. **ReplSIM**: freeze starts (yellow). **NotMe** cancels it, or wait 20 s and a PIN is needed.

## If something goes wrong
- **Controller says "TPM missing" or "SIM card missing" right away:** the boards may not be
  linked, or the other board hasn't finished starting. Check the four UART wires, then press
  Play again. If it still happens, raise `REPLY_TIMEOUT_MS` from 600 to 1000 in the Controller.
- **Garbage text on a Serial Monitor:** Velxio's MicroPython serial uses USB, so UART0 should be free.
  If not, change `TPM_LINK` in the Controller to `(1, 8, 9)` and wire the TPM board's UART1 instead
  (change the `UART(0, ... Pin(0) ... Pin(1))` line in `tpm_device/main.py` to match).
- **"No module named ..." or file errors:** make sure each board has exactly one file named `main.py`.
- **Timing feels slow:** this build uses slower checks (every 0.5 s presence, every 1.5 s signature)
  because messages between simulated boards can lag.
