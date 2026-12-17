"""Create a disposable test guest source tree. No flash operations."""
from pathlib import Path
import shutil
import sys

here = Path(__file__).resolve().parent
dst = Path(sys.argv[1])
(dst/'main').mkdir(parents=True, exist_ok=False)
for rel in ('CMakeLists.txt', 'sdkconfig.defaults', 'main/CMakeLists.txt'):
    shutil.copyfile(here/'confirm-crash'/rel, dst/rel)
shutil.copyfile(here/'freeze.c', dst/'main/main.c')
shutil.copyfile(here.parent/'guest/p4_watch.h', dst/'main/p4_watch.h')
