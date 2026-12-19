#!/usr/bin/env python3
"""Co-simulation ORBE pour ESP-EMU : XL9535, ES8311 et haut-parleur I2S.

Branche le bus I2C du codec (SDA 20, SCL 21, adresse 0x18), celui de
l'expandeur (SDA 7, SCL 8, adresse 0x20) et la sortie I2S DOUT 10.
L'ES8311 répond à l'ID 0x83/0x11 et enregistre les écritures de registres ;
l'XL9535 est un fichier de registres ; l'I2S est enregistré en WAV.

    python cosim_orbe_board.py 5593 --wav out.wav
    esp-emu ... --cosim-tcp 127.0.0.1:5593
"""
import argparse
import os
import struct
import sys
import wave

TOOLS = os.environ.get("ESP_EMU_TOOLS", r"E:/P4-1217/emu-P4/esp-emulator-1.6.0/tools")
sys.path.insert(0, TOOLS)
from cosim_tcp import wire  # noqa: E402
from cosim_tcp.device import Device, Session  # noqa: E402


class OrbeBoard(Device):
    name = None

    @staticmethod
    def arguments(ap):
        ap.add_argument("--port", type=int, required=True)
        ap.add_argument("--wav", default="orbe_audio.wav")
        ap.add_argument("--absent", default="", help="es8311,xl9535 : composants qui ne répondent pas")

    def __init__(self, args):
        super().__init__(args)
        self.absent = {x.strip() for x in args.absent.split(",") if x.strip()}
        self.ptrs = {0x18: 0, 0x20: 0}
        self.regs = {
            0x18: {},
            0x20: {0x02: 0xFF, 0x03: 0xFF, 0x06: 0xFF, 0x07: 0xFF},
        }
        self.es_writes = 0
        self.es_old0 = []
        self.es_0x00 = 0
        self.xl_writes = 0
        self.xl_0x02 = 0xFF
        self.fmt = None
        self.heard = 0
        self.pcm = bytearray()
        self.wav = None
        self.ack_es = 0
        self.ack_xl = 0

    def claims(self):
        out = []
        if "es8311" not in self.absent:
            out.append(wire.i2c_claim(0x18, 21, 20))
        if "xl9535" not in self.absent:
            out.append(wire.i2c_claim(0x20, 8, 7))
        out.append(wire.i2s_claim(10, None))
        return out

    def attached(self, ack):
        print("orbe-board: attached", flush=True)

    def _xfer(self, addr, regs, t):
        if t.write:
            if len(t.write) >= 2:
                r = t.write[0]
                for i, b in enumerate(t.write[1:]):
                    regs[(r + i) & 0xFF] = b
                self.ptrs[addr] = (r + len(t.write) - 1) & 0xFF
            else:
                self.ptrs[addr] = t.write[0]
            if t.read_len == 0:
                return True, b""
        data = bytearray()
        p = self.ptrs[addr]
        for _ in range(t.read_len):
            if addr == 0x18 and p == 0xFD:
                data.append(0x83)
            elif addr == 0x18 and p == 0xFE:
                data.append(0x11)
            else:
                data.append(regs.get(p, 0))
            p = (p + 1) & 0xFF
        self.ptrs[addr] = p
        return True, bytes(data)

    def i2c(self, t):
        if t.addr == 0x18:
            if "es8311" in self.absent:
                return False, b""
            before = self.regs[0x18].get(0x00, 0)
            ack, data = self._xfer(0x18, self.regs[0x18], t)
            if len(t.write) >= 2:
                self.es_writes += len(t.write) - 1
                after = self.regs[0x18].get(0x00, 0)
                if after != before:
                    self.es_old0.append((before, after))
                self.es_0x00 = after
            return ack, data
        if t.addr == 0x20:
            if "xl9535" in self.absent:
                return False, b""
            ack, data = self._xfer(0x20, self.regs[0x20], t)
            if len(t.write) >= 2:
                self.xl_writes += len(t.write) - 1
                self.xl_0x02 = self.regs[0x20].get(0x02, 0xFF)
            return ack, data
        return False, b""

    def i2s_format(self, receive, rate, channels, bits):
        if receive:
            return
        print(f"orbe-board: i2s tx format {rate} Hz {channels}ch {bits}bit", flush=True)
        if self.wav is None:
            self.fmt = (rate, channels, bits)
            self.wav = wave.open(self.args.wav, "wb")
            self.wav.setnchannels(channels)
            self.wav.setsampwidth(bits // 8)
            self.wav.setframerate(rate)

    def i2s_out(self, pcm):
        if pcm and self.wav is not None:
            self.wav.writeframes(pcm)
            self.pcm.extend(pcm)
            self.heard += len(pcm)

    def closed(self):
        if self.wav is not None:
            self.wav.close()
        frames = 0
        peak = 0
        nonzero = 0
        if self.fmt and self.pcm:
            rate, channels, bits = self.fmt
            width = bits // 8
            frames = len(self.pcm) // (channels * width)
            if width == 2:
                vals = struct.unpack("<%dh" % (len(self.pcm) // 2), self.pcm[:len(self.pcm) // 2 * 2])
                peak = max((abs(v) for v in vals), default=0)
                nonzero = sum(1 for v in vals if v != 0)
        dur_ms = (frames * 1000 // self.fmt[0]) if self.fmt else 0
        print(
            f"orbe-board: es8311 writes={self.es_writes} acks={self.ack_es} "
            f"xu00={self.es_0x00:02x} x31={self.regs[0x18].get(0x31,0):02x} "
            f"x32={self.regs[0x18].get(0x32,0):02x}",
            flush=True,
        )
        print(
            f"orbe-board: xl9535 writes={self.xl_writes} out0={self.xl_0x02:02x} "
            f"5v={(self.xl_0x02 >> 6) & 1}",
            flush=True,
        )
        print(
            f"orbe-board: wav={self.args.wav} format={self.fmt} bytes={self.heard} "
            f"frames={frames} ms={dur_ms} peak={peak} nonzero={nonzero}",
            flush=True,
        )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("port", type=int)
    ap.add_argument("--wav", default="orbe_audio.wav")
    ap.add_argument("--absent", default="")
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    dev = OrbeBoard(argparse.Namespace(port=args.port, wav=args.wav, absent=args.absent))
    session = Session(args.port, [dev], host=args.host, name="orbe-board")
    failed = session.run()
    if failed:
        sys.exit("\n".join(failed))


if __name__ == "__main__":
    main()
