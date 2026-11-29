# =====================================================
#  PICO #3  -  AEGIS SMART SIM  (file name: main.py)
#  Stores its own data: bound TPM ID + key, golden PCR, zone.
#  Issues challenges, verifies the TPM's answer.
#  Talks to the controller over UART0 (GP0 TX, GP1 RX).
#  Own control:  GP22 button = Master PIN
# =====================================================
import time, os, hashlib, ubinascii
from machine import Pin, UART


def _h(data):
    return hashlib.sha256(data).digest()


def hmac(key, msg):
    key = key + b"\x00" * (64 - len(key))
    inner = _h(bytes(k ^ 0x36 for k in key) + msg)
    return _h(bytes(k ^ 0x5C for k in key) + inner)


def hexs(b):
    return ubinascii.hexlify(b).decode()


def golden_pcr_hex():
    """What a clean phone's PCR must equal (published by the OEM)."""
    pcr = b"\x00" * 32
    for stage in ("firmware", "bootloader", "os"):
        pcr = _h(pcr + _h(stage.encode()))
    return hexs(pcr)


GOLDEN = golden_pcr_hex()
pin_btn = Pin(22, Pin.IN, Pin.PULL_UP)

# ---- data stored on the SIM ----
S = {"imsi": "IMSI-0001",
     "bound_id": "TPM-A", "bound_key": b"key-of-phone-A",
     "zone": "Zone-1", "nonce": None, "count": 0, "pin_latch": False}


def new_nonce():
    S["count"] += 1
    return "%d-%d-%s" % (S["count"], time.ticks_us(), hexs(os.urandom(2)))


def handle(parts):
    cmd = parts[0]
    if cmd == "PING":
        return "PONG"

    if cmd == "CHALLENGE":                        # fresh single-use number
        S["nonce"] = new_nonce()
        return S["nonce"]

    if cmd == "VERIFY" and len(parts) == 5:       # nonce id pcr sig
        nonce, tid, pcr_hex, sig_hex = parts[1:]
        ok_nonce = (nonce == S["nonce"])
        S["nonce"] = None                         # never accept it twice
        if not ok_nonce:
            return "STALE_NONCE"
        if S["bound_id"] is None or tid != S["bound_id"]:
            return "UNKNOWN_TPM"
        try:
            pcr = ubinascii.unhexlify(pcr_hex)
        except Exception:
            return "BAD_SIGNATURE"
        expect = hexs(hmac(S["bound_key"], nonce.encode() + pcr + tid.encode()))
        if expect != sig_hex:
            return "BAD_SIGNATURE"
        if pcr_hex != GOLDEN:
            return "TAMPERED"
        return "OK"

    if cmd == "BIND" and len(parts) == 3:         # id keyhex (after Master PIN)
        S["bound_id"] = parts[1]
        S["bound_key"] = ubinascii.unhexlify(parts[2])
        print("[SIM] now bound to", parts[1])
        return "OK"

    if cmd == "UNBIND":                           # carrier gives a fresh SIM
        S["bound_id"], S["bound_key"] = None, None
        print("[SIM] replacement SIM provisioned: no phone bound")
        return "OK"

    if cmd == "ZONE_CHECK" and len(parts) == 2:
        return "OK" if parts[1] == S["zone"] else "MISMATCH"

    if cmd == "SET_ZONE" and len(parts) == 2:
        S["zone"] = parts[1]
        return "OK"

    if cmd == "PIN_ARM":                          # forget old presses
        S["pin_latch"] = False
        return "OK"

    if cmd == "PIN":                              # pressed since PIN_ARM?
        got = S["pin_latch"]
        S["pin_latch"] = False
        return "1" if got else "0"

    return "ERR"


def run():
    uart = UART(0, baudrate=115200, tx=Pin(0), rx=Pin(1))
    buf = b""
    print("SIM device ready. Bound to:", S["bound_id"])
    while True:
        if pin_btn.value() == 0:                  # Master PIN pressed
            S["pin_latch"] = True

        if uart.any():
            buf += uart.read()
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    parts = line.decode().strip().split(" ")
                    reply = handle(parts) if parts[0] else None
                except Exception:
                    reply = "ERR"
                if reply is not None:
                    uart.write(reply + "\n")
        time.sleep_ms(2)


if __name__ == "__main__":
    run()
