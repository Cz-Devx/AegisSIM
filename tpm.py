# =====================================================
#  PICO #2  -  SIMULATED TPM 2.0 CHIP  (file name: main.py)
#  Holds a secret key + a PCR "health record".
#  Talks to the controller over UART0 (GP0 TX, GP1 RX).
#  Own controls:  GP16 button = infect / clean the phone
#                 GP17 button = swap between Phone A / Phone B identity
#  NOTE: a Pico is NOT tamper-proof; this simulates the protocol.
# =====================================================
import time, hashlib, ubinascii
from machine import Pin, UART

BOOT_STAGES = ("firmware", "bootloader", "os")


def _h(data):
    return hashlib.sha256(data).digest()


def hmac(key, msg):
    key = key + b"\x00" * (64 - len(key))
    inner = _h(bytes(k ^ 0x36 for k in key) + msg)
    return _h(bytes(k ^ 0x5C for k in key) + inner)


def hexs(b):
    return ubinascii.hexlify(b).decode()


class Chip:
    """One phone's TPM identity: ID, secret key, PCR health record."""
    def __init__(self, chip_id, key):
        self.id = chip_id
        self.key = key
        self.reboot()

    def _extend(self, stage):                    # PCR_new = H(PCR_old + H(stage))
        self.pcr = _h(self.pcr + _h(stage.encode()))

    def reboot(self):                            # clean measured boot
        self.pcr = b"\x00" * 32
        for stage in BOOT_STAGES:
            self._extend(stage)
        self.infected = False

    def infect(self):                            # PCRs can only be extended
        self._extend("spyware.bin")
        self.infected = True


chip_a = Chip("TPM-A", b"key-of-phone-A")         # owner's phone
chip_b = Chip("TPM-B", b"key-of-phone-B")         # thief's / new phone

swap_btn = Pin(17, Pin.IN, Pin.PULL_UP)           # press = other phone's chip
spy_btn = Pin(16, Pin.IN, Pin.PULL_UP)            # press = toggle spyware
phone = {"b": False}                              # which identity is active


def current():
    return chip_b if phone["b"] else chip_a


def handle(parts):
    """One command in, one reply out. Secrets never leave except ENROL."""
    chip = current()
    cmd = parts[0]
    if cmd == "PING":
        return "PONG"
    if cmd == "QUOTE" and len(parts) == 2:        # sign nonce + PCR + ID
        sig = hmac(chip.key, parts[1].encode() + chip.pcr + chip.id.encode())
        print("[TPM] signed challenge as %s (spyware=%s)" % (chip.id, chip.infected))
        return "%s %s %s" % (chip.id, hexs(chip.pcr), hexs(sig))
    if cmd == "ENROL":                            # pairing stand-in
        return "%s %s" % (chip.id, hexs(chip.key))
    return "ERR"


def run():
    uart = UART(0, baudrate=115200, tx=Pin(0), rx=Pin(1))
    buf = b""
    was_down = False
    swap_was_down = False
    print("TPM device ready. Identity:", current().id)
    while True:
        sdown = swap_btn.value() == 0             # swap button (edge)
        if sdown and not swap_was_down:
            time.sleep_ms(30)
            phone["b"] = not phone["b"]
            print("[TPM] now acting as", current().id)
        swap_was_down = sdown

        down = spy_btn.value() == 0               # spyware button (edge)
        if down and not was_down:
            time.sleep_ms(30)
            chip = current()
            if chip.infected:
                chip.reboot()
            else:
                chip.infect()
            print("[TPM] %s spyware = %s" % (chip.id, chip.infected))
        was_down = down

        if uart.any():                            # read command lines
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
