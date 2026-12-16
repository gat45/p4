"""Offline SDK format test with synthetic audio only. Add SDK linux/src to PYTHONPATH."""
import asyncio
import math
import os
import struct
import tempfile
import unittest
from unittest.mock import patch

from musegadget.voice_audio import WavAudio
import muse


class BridgeTest(unittest.TestCase):
    def test_roundtrip(self):
        names = {}

        def memory(name):
            fd, path = tempfile.mkstemp()
            names[fd] = path
            self.addCleanup(os.unlink, path)
            return fd

        async def loopback(audio):
            total = 0
            async for frame in audio.frames():
                self.assertLessEqual(len(frame), 1920)
                audio.write(frame)
                total += len(frame)
            self.assertEqual(total, 144000)

        def invoke(cmd, pass_fds, **kwargs):
            self.assertEqual(cmd[:4], ["musegadget", "voice-call", "--vm-id", "test"])
            audio = WavAudio(*(names[fd] for fd in pass_fds))
            try:
                asyncio.run(loopback(audio))
            finally:
                audio.close()

        pcm = struct.pack("<48000h", *(int(8000*math.sin(i*.12)) for i in range(48000)))
        with patch.object(os, "memfd_create", memory, create=True), \
                patch.object(muse.subprocess, "run", invoke):
            response = muse.ask("test", pcm)
        self.assertEqual(len(response), len(pcm))
        values = struct.unpack("<48000h", response)
        self.assertLess(max(abs(v-8000*math.sin(i*.12)) for i,v in enumerate(values[:-1])), 40)

    def test_invalid_audio(self):
        for data in (b"", b"x"):
            with self.assertRaises(ValueError):
                muse.convert(data, 24000, 16000)


if __name__ == "__main__":
    unittest.main()
