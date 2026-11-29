# =====================================================
#  PICO #1  -  PHONE CONTROLLER + CARRIER  (file name: main.py)
#  Velxio build: slower, forgiving timings for browser simulation
#  Talks to two OTHER Picos over UART:
#     UART0 (GP0 TX, GP1 RX)  <->  TPM Pico
#     UART1 (GP4 TX, GP5 RX)  <->  SIM Pico
#  Locked at start. Pings both devices ~5x per second and runs a
#  fresh signature check every second. A device that stops
#  answering (unplugged wire, crashed board) = instant LOCK.
# =====================================================
import time
from machine import Pin, UART

# ---------------- CONFIG ----------------
PRESENCE_MS = 500       # "are you there?" ping to both devices
HEARTBEAT_MS = 1500     # full challenge/signature check
PING_MS = 10000         # real world: tower-zone ping every 30 minutes
FREEZE_MS = 20000       # real world: 7-day replacement freeze
PIN_WAIT_MS = 10000
REPLY_TIMEOUT_MS = 600  # no answer within this = device missing
                        # (if you see false 'missing', raise this to 1000)
ZONES = ["Zone-1", "Zone-2", "Zone-3"]

# ---------------- HARDWARE ----------------
# (uart id, TX pin, RX pin). If the Serial Monitor shows garbage from the
# TPM link, change the TPM link to UART1 on GP8/GP9 (and rewire).
TPM_LINK = (0, 0, 1)
SIM_LINK = (1, 4, 5)
tpm = UART(TPM_LINK[0], baudrate=115200, tx=Pin(TPM_LINK[1]), rx=Pin(TPM_LINK[2]))
sim = UART(SIM_LINK[0], baudrate=115200, tx=Pin(SIM_LINK[1]), rx=Pin(SIM_LINK[2]))

red = Pin(14, Pin.OUT)      # locked
green = Pin(15, Pin.OUT)    # network unlocked
yellow = Pin(13, Pin.OUT)   # replacement SIM frozen
blue = Pin(12, Pin.OUT)     # alert / PIN wait


def button(gp):
    return Pin(gp, Pin.IN, Pin.PULL_UP)


b_login = button(16)     # start / re-start the TAD check
b_zone = button(19)      # move to the next tower zone
b_replace = button(20)   # attacker requests replacement SIM
b_notme = button(21)     # owner: "It wasn't me"


def pressed(b):
    if b.value() == 0:
        time.sleep_ms(30)
        if b.value() == 0:
            while b.value() == 0:
                time.sleep_ms(10)
            return True
    return False


# ---------------- UART HELPER ----------------
def ask(uart, line, timeout=REPLY_TIMEOUT_MS):
    """Send one line, wait for one reply line. None = no answer."""
    while uart.any():
        uart.read()                              # drop stale bytes
    uart.write(line + "\n")
    buf = b""
    end = time.ticks_add(time.ticks_ms(), timeout)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        if uart.any():
            buf += uart.read()
            if b"\n" in buf:
                try:
                    return buf.split(b"\n")[0].decode().strip()
                except Exception:
                    return None
        time.sleep_ms(2)
    return None


# ---------------- STATE ----------------
unlocked = False
freeze_end = None
zone = 0


def show_leds():
    green.value(1 if unlocked else 0)
    red.value(0 if unlocked else 1)
    yellow.value(1 if freeze_end is not None else 0)


def lock(why):
    global unlocked
    was = unlocked
    unlocked = False
    show_leds()
    if was or why:
        print("  -> LOCKED (%s). Zero signal, emergency 112/911 only." % why)


def unlock():
    global unlocked
    unlocked = True
    show_leds()
    print("  -> UNLOCKED: calls, SMS and data enabled")


def devices_ok():
    """Presence check: both devices must answer PING."""
    if ask(tpm, "PING") != "PONG":
        return False, "TPM missing"
    if ask(sim, "PING") != "PONG":
        return False, "SIM card missing"
    return True, "OK"


def email(subject):
    print("  [GMAIL] to user@gmail.com | %s" % subject)
    blue.on(); time.sleep_ms(300); blue.off()


def ask_pin():
    """Press the PIN button on the SIM board in time = Master PIN."""
    print("  >> MASTER PIN REQUIRED: press the PIN button on the SIM board within %d s"
          % (PIN_WAIT_MS // 1000))
    if ask(sim, "PIN_ARM") is None:
        return False
    end = time.ticks_add(time.ticks_ms(), PIN_WAIT_MS)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        blue.toggle()
        reply = ask(sim, "PIN")
        if reply is None:                        # SIM disappeared while waiting
            break
        if reply == "1":
            blue.off()
            print("  Master PIN accepted")
            return True
        time.sleep_ms(100)
    blue.off()
    print("  No PIN entered")
    return False


# ---------------- TAD CHECK ----------------
def attest(allow_pin):
    """SIM challenges -> TPM signs -> SIM verifies. Returns (ok, reason)."""
    for attempt in range(2):
        nonce = ask(sim, "CHALLENGE")                         # Aegis side
        if nonce is None:
            return False, "SIM card missing"
        quote = ask(tpm, "QUOTE " + nonce)                    # TPM side
        if quote is None:
            return False, "TPM missing"
        result = ask(sim, "VERIFY %s %s" % (nonce, quote))    # Aegis side
        if result is None:
            return False, "SIM card missing"
        if result == "OK":
            return True, "OK"
        if result == "UNKNOWN_TPM" and allow_pin and attempt == 0:
            print("  Unknown phone chip -> Master PIN needed to re-bind")
            if not ask_pin():
                return False, "wrong phone, no PIN"
            enrol = ask(tpm, "ENROL")                         # "id keyhex"
            if enrol is None:
                return False, "TPM missing"
            if ask(sim, "BIND " + enrol) is None:
                return False, "SIM card missing"
            print("  SIM bound to", enrol.split(" ")[0])
            continue
        return False, result
    return False, "attestation failed"


def check_zone():
    z = ZONES[zone]
    result = ask(sim, "ZONE_CHECK " + z)
    if result == "OK":
        return True
    if result is None:
        return False
    print("  Location changed -> %s. Master PIN needed" % z)
    if ask_pin():
        ask(sim, "SET_ZONE " + z)
        return True
    return False


def login():
    print("\n[TAD] 1) TPM signs   2) Aegis verifies   3) Device unlocks")
    ok, why = devices_ok()
    if ok:
        ok, why = attest(True)
    if ok and not check_zone():
        ok, why = False, "location mismatch"
    if ok:
        unlock()
    else:
        lock(why)


# ---------------- MAIN LOOP ----------------
def run():
    global freeze_end, zone
    print("=== AegisSIM controller (3-Pico build) ===")
    print("SIM is LOCKED. Press LOGIN (GP16) to start.")
    show_leds()
    t0 = time.ticks_ms()
    last_presence = last_hb = last_ping = t0

    while True:
        now = time.ticks_ms()

        if pressed(b_login):
            login()
            last_presence = last_hb = last_ping = time.ticks_ms()

        if pressed(b_zone):
            zone = (zone + 1) % len(ZONES)
            print("\n[ACTION] phone moved to %s (checked at next ping)" % ZONES[zone])

        if pressed(b_replace) and freeze_end is None:
            freeze_end = time.ticks_add(time.ticks_ms(), FREEZE_MS)
            show_leds()
            print("\n[CARRIER] Replacement SIM requested -> FROZEN 7 days (demo 20 s)")
            email("Someone requested a replacement SIM. Not you? Click 'It wasn't me'")

        if pressed(b_notme) and freeze_end is not None:
            freeze_end = None
            show_leds()
            print("\n[ACTION] 'It wasn't me' clicked")
            email("Replacement SIM cancelled. Account protected")

        if freeze_end is not None and time.ticks_diff(now, freeze_end) >= 0:
            freeze_end = None
            ask(sim, "UNBIND")                    # fresh SIM, no phone bound
            print("\n[CARRIER] Freeze over: replacement SIM active but unbound")
            lock("replacement SIM needs PIN + LOGIN")

        # ----- constant protection while unlocked -----
        if unlocked:
            if time.ticks_diff(now, last_presence) >= PRESENCE_MS:
                last_presence = now
                ok, why = devices_ok()
                if not ok:
                    print("\n[WATCHDOG] %s" % why)
                    lock(why)
            if unlocked and time.ticks_diff(now, last_hb) >= HEARTBEAT_MS:
                last_hb = now
                ok, why = attest(False)
                if not ok:
                    print("\n[WATCHDOG] attestation failed: %s" % why)
                    lock(why)
                elif time.ticks_diff(now, last_ping) >= PING_MS:
                    last_ping = now
                    print("\n[PING] tower-zone check")
                    if not check_zone():
                        lock("location mismatch")

        time.sleep_ms(20)


if __name__ == "__main__":
    run()
