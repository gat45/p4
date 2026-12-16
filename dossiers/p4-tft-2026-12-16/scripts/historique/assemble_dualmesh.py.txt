"""Build the USB installation image offline. This script never opens a serial port."""
import argparse
import hashlib
from pathlib import Path

def checked(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit(f"Unexpected SHA-256 for {path}")
    return data

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path, help="DualMesh v0.2.0 dualmesh-launcher-merged.bin")
    parser.add_argument("output", type=Path, help="New .bin path, must not exist")
    args = parser.parse_args()
    launcher = checked(args.launcher, "7e5ee85fc5d9679b55b99ae6c183eb9df781891d242ec239538b6a361ea0ce21")
    app = checked(Path(__file__).parent / "Meck-Orbe-TFT-HI8561-SX1262-K270-BLE-app.bin",
                  "82e4572e80f1197ab37935a62a7195f00db7f26a67f468bb064ed84af4f77466")
    image = launcher.ljust(0x100000, b"\xff") + app
    digest = hashlib.sha256(image).hexdigest()
    if digest != "a5c5ff3f9c757c53b7ce0a1555f298c13c0cd4457b09b8959f62a6203e420278":
        raise SystemExit("Unexpected combined image")
    with args.output.open("xb") as f:
        f.write(image)
    print(digest, args.output)

if __name__ == "__main__":
    main()
