"""Audit linked Meck ELF for the expected IDF 5.5 NVS call paths."""
import subprocess
import sys
from pathlib import Path

elf = Path(sys.argv[1])
symbols = subprocess.check_output(
    ['riscv32-esp-elf-nm', '--defined-only', str(elf)], text=True)
names = {s.split()[-1] for s in symbols.splitlines() if s.split()}
required = {'__wrap_nvs_flash_init', '__wrap_nvs_open', 'nvs_flash_init_partition',
            'nvs_open_from_partition'}
unexpected = names.intersection({'nvs_flash_init', 'nvs_open', 'nvs_flash_deinit',
                                 'nvs_flash_erase', 'nvs_flash_erase_partition'})
if unexpected or required - names:
    raise SystemExit(f'Check NVS linkage. Unexpected {sorted(unexpected)}, missing {sorted(required - names)}')
print('PASS linked Meck ELF uses', ', '.join(sorted(required)))
