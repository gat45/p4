"""Materialize only the six board dependencies alongside this project. Never update an existing checkout."""
import pathlib
import subprocess

base = pathlib.Path(__file__).resolve().parents[1] / "T-Display-P4" / "libraries"
pins = {
    "Llgok/arduino_cpp_bus_driver": "414a5227e5608cc7aaa10c659f58772fdd2940c9",
    "Llgok/cpp_bus_driver": "b8e573b1b255ba62415490f3e88745e7115955fe",
    "Llgok/icm20948_we": "619f820b3a3b12241c99c912d483d291d89ff801",
    "Xinyuan-LilyGO/lilygo_device_driver": "c7f71409db22422799b22c9550da7ffbdd7477ce",
    "Llgok/radiolib_cpp_bus_driver": "8d76e8024b52f78df3e916463882f3cd8550473a",
    "Llgok/usp_cpp_bus_driver": "8040e4e25a7f21b23d251d72fa12471f4934bffd",
}

for repo, sha in pins.items():
    path = base / repo.split("/")[1]
    git = ["git", "-C", str(path)]
    if not path.exists():
        path.mkdir(parents=True)
        subprocess.run(git + ["init", "-q"], check=True)
        subprocess.run(git + ["fetch", "--depth=1", f"https://github.com/{repo}.git", sha], check=True)
        subprocess.run(git + ["checkout", "--detach", sha], check=True)
        if repo == "Llgok/usp_cpp_bus_driver":
            subprocess.run(git + ["submodule", "update", "--init", "--recursive"], check=True)
    if not (path / ".git").exists():
        raise SystemExit(f"Unmanaged directory, left intact: {path}")
    if subprocess.check_output(git + ["rev-parse", "HEAD"], text=True).strip() != sha:
        raise SystemExit(f"Wrong revision, left intact: {path}")
    if subprocess.check_output(git + ["status", "--porcelain"]):
        raise SystemExit(f"Local changes, left intact: {path}")
    if repo == "Llgok/usp_cpp_bus_driver":
        sub = subprocess.check_output(git + ["submodule", "status"], text=True)
        if not sub.startswith(" 351b2015350670eb4dfa3aec35eb04433e062654 "):
            raise SystemExit("Expected the pinned USP submodule")
    print(repo, sha)
