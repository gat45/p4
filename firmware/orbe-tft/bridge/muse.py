"""Orbe P4 USB push-to-talk via the official Linux Muse Gadget SDK."""
import argparse
import array
import os
import shutil
import struct
import subprocess
import sys
import time
import wave
import zlib

import serial


def convert(data, src, dst):
    """Mono s16le at either 16 or 24 kHz. Integer phase avoids clock drift."""
    if not data or len(data) % 2:
        raise ValueError("invalid PCM")
    samples = array.array("h", data)
    if sys.byteorder != "little":
        samples.byteswap()
    out = array.array("h")
    for pos in range(0, len(samples)*dst, src):
        i, frac = divmod(pos, dst)
        a = samples[i]
        b = samples[min(i+1, len(samples)-1)]
        out.append((a*(dst-frac) + b*frac)//dst)
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def ask(vm, pcm):
    # Anonymous RAM files satisfy WavAudio's seek requirement. No named recordings.
    with os.fdopen(os.memfd_create("input"), "w+b") as inp, \
            os.fdopen(os.memfd_create("output"), "w+b") as out:
        with wave.open(inp, "wb") as w:
            w.setparams((1, 2, 24000, 0, "NONE", "NONE"))
            w.writeframes(convert(pcm, 16000, 24000))
        inp.flush()
        fds = (inp.fileno(), out.fileno())
        subprocess.run(["musegadget", "voice-call", "--vm-id", vm,
                        "--in-wav", f"/proc/self/fd/{fds[0]}",
                        "--out-wav", f"/proc/self/fd/{fds[1]}",
                        "--idle-timeout", "8", "--overall-timeout", "30"],
                       pass_fds=fds, check=True, timeout=50)
        out.seek(0)
        with wave.open(out, "rb") as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 24000):
                raise ValueError("unexpected Muse format")
            return convert(w.readframes(30*24000), 24000, 16000)


def request(port, probe):
    marker = b"TEST" if probe else b"MIC1"
    end = time.monotonic()+10 if probe else float("inf")
    next_ping = 0
    tail = b""
    while time.monotonic() < end:
        if time.monotonic() >= next_ping:
            port.write(b"MU1?" if probe else b"MU1!")
            next_ping = end if probe else time.monotonic()+1
        tail = (tail+port.read(1))[-4:]
        if tail != marker:
            continue
        header = port.read(12)
        if len(header) != 12:
            continue
        tag, size, crc = struct.unpack("<III", header)
        if not 0 < size <= 96000 or size % 2:
            continue
        data = bytearray()
        while len(data) < size:
            block = port.read(min(2048, size-len(data)))
            if not block:
                raise TimeoutError("short USB request")
            data.extend(block)
        if zlib.crc32(data) != crc:
            raise ValueError("USB CRC mismatch")
        return tag, bytes(data)
    raise TimeoutError("no P4 probe")


def serve(port, probe, vm):
    while True:
        tag, data = request(port, probe)
        try:
            if probe:
                reply = convert(convert(data, 16000, 24000), 24000, 16000)
            else:
                reply = ask(vm, data)
        except Exception as exc:
            print("Muse error", type(exc).__name__, flush=True)
            reply = b""
        port.write(struct.pack("<4sIII", b"RSP2", tag, len(reply), zlib.crc32(reply)))
        for start in range(0, len(reply), 96):
            if port.read(1) != b"+":
                raise TimeoutError("missing P4 receive credit")
            port.write(reply[start:start+96])
        port.flush()
        del data, reply
        until = time.monotonic()+34
        while time.monotonic() < until:
            line = port.readline()
            if b"orbe_audio: Muse " in line and b"reply_samples=" in line:
                print(line.decode(errors="replace").strip(), flush=True)
                if probe and b"reply_samples=4800 ESP_OK" not in line:
                    raise RuntimeError("probe failed")
                if probe:
                    return
                break
            if b"test done ESP_ERR" in line:
                raise RuntimeError("P4 rejected response")
        else:
            raise TimeoutError("missing P4 playback acknowledgement")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("port")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--probe", action="store_true")
    mode.add_argument("--vm-id")
    args = parser.parse_args()
    if not args.probe:
        if not args.vm_id or not hasattr(os, "memfd_create") or not shutil.which("musegadget"):
            parser.error("Use a paired Linux Muse Gadget host with the official CLI")
        status = subprocess.run(["musegadget", "info"], capture_output=True, timeout=10)
        if status.returncode or not any(x.split() == [b"paired:", b"yes"]
                                        for x in status.stdout.splitlines()):
            parser.error("Pair this host with Muse first (musegadget pair)")
    link = serial.Serial(None, 460800, timeout=.25, write_timeout=30)
    link.port = args.port
    link.dtr = link.rts = False
    with link:
        serve(link, args.probe, args.vm_id)
