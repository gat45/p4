"""ESP-EMU R2.4. Exercise only disposable virtual images generated on the host."""
import hashlib
from pathlib import Path
import struct
import subprocess as sp
import sys
import tempfile

factory, folder = map(Path, sys.argv[1:3])
base = bytearray(factory.read_bytes())
assert factory.suffix == '.virtual' and len(base) == 0x1000000
legacy = slice(0x9000, 0xf000)
backup = slice(0x14000, 0x1a000)
journal = slice(0x1a000, 0x1b000)
mesh = slice(0xf20000, 0xf30000)
for a in [legacy, backup, journal, mesh]:
    assert all(v == 255 for v in base[a])
base[legacy] = (folder/'old.bin').read_bytes()
base[mesh] = (folder/'dest.bin').read_bytes()
assert b'Synthetic62' in base[legacy] and b'dest-only' in base[mesh]
ff = 0xffffffff
pending, done = 0x4147494d, 0x4447494d
ok = 'MIG result: Migration NVS verifiee'
again = 'MIG result: Migration deja terminee'
err = 'MIG result: Erreur NVS'

def state(image):
    return struct.unpack_from('<II', image[journal], 40)

def decode(data):
    """Independent decoder for new, non-wrapped v2 fixtures and imported keys."""
    names, chunks, result = {}, {}, {}
    for off in range(0, len(data), 4096):
        page = data[off:off+4096]
        i = 0
        while i < 126:
            if (page[32+i//4] >> (2*(i%4))) & 3 != 2:
                i += 1
                continue
            start = 64+32*i
            h = page[start:start+32]
            ns, kind, span, chunk = h[:4]
            assert span and i+span <= 126
            i += span
            key = h[8:24].split(b'\0')[0].decode()
            if ns == 0:
                names[h[24]] = key
                continue
            k = names[ns], key
            if kind in (0x21, 0x42):
                length = int.from_bytes(h[24:26], 'little')
                value = page[start+32:start+32+length]
                if kind == 0x42:
                    chunks[k, chunk] = value
                    continue
            elif kind == 0x48:
                value = b''.join(chunks[k, j] for j in range(h[29], h[29]+h[28]))
                assert len(value) == int.from_bytes(h[24:28], 'little')
            else:
                assert kind in (1, 2)
                value = h[24:24+kind]
            assert k not in result
            result[k] = (kind, value)
    return result

expected = decode(base[legacy])
del expected['foreign', 'other']
assert len(expected) == 9
expected.update(decode(base[mesh]))
assert expected['meshcore', 'contacts'][1] == (folder/'contacts.dat').read_bytes()

def check(data):
    assert data[backup] == base[legacy]
    assert data[journal][4:36] == hashlib.sha256(base[legacy]).digest()
    assert state(data) == (pending, done)
    assert struct.unpack_from('<I', data[journal], 48)[0] == 0x5347494d
    assert decode(data[mesh]) == expected
    assert b'default-only' not in data[mesh]

def call(*args):
    return sp.check_output(args, stderr=sp.STDOUT, stdin=sp.DEVNULL)

with tempfile.TemporaryDirectory(dir=folder) as tmp:
    root = Path(tmp)
    flash, card = root/'copy.virtual', root/'card.img'
    call('mkfs.fat', '-C', '-F', '32', card, '65536')
    call('mmd', '-i', card, '::/meshcore')
    call('mcopy', '-i', card, folder/'sd.dat', '::/meshcore/contacts.bin')
    sd_hash = hashlib.sha256(card.read_bytes()).digest()

    def run(image, name, stop=ok, cmd='nvs-migrate'):
        flash.write_bytes(image)
        ef = root/(name+'.efuse')
        call('python3', 'make-efuse.py', '--chip', 'esp32p4', '--chip-rev', '1.0', '-o', ef)
        lines = call('./esp-emu', '--chip', 'esp32p4', '--rom', 'esp32p4_rev0_rom.elf',
                     '--efuse', ef, '--psram-size', '32M', '--net', 'user', '--firmware', flash,
                     '--sd', str(card)+',slot=0', '--timeout', '30s', '--save-state',
                     '--inject-on', 'Returned from app_main', '--inject', cmd+r'\n',
                     '--exit-on', stop).decode(errors='replace')
        (folder/(name+'.log')).write_text(lines)
        uart = '\n'.join(l for l in lines.splitlines() if 'cli::' not in l)
        assert uart.count('R2: recovery entered') == 1 and stop in uart and 'guest once' not in uart, uart[-600:]
        data = flash.read_bytes()
        for region in [slice(0, backup.start), slice(journal.stop, mesh.start), slice(mesh.stop, None)]:
            assert data[region] == image[region], name
        assert hashlib.sha256(card.read_bytes()).digest() == sd_hash
        print(name, stop, 'journal', *map(hex, state(data)), flush=True)
        return data

    for i, stage in enumerate(['snapshot first block', 'raw backup verified', 'pending',
                               'first key verified', 'before commit']):
        part = run(base, f'cut{i}', 'MIG '+stage)
        assert state(part) == ((ff, ff) if i < 2 else (pending, ff))
        if i == 0:
            assert part[backup] != base[legacy] and part[backup][:1024] == base[legacy][:1024]
        else:
            assert part[backup] == base[legacy]
        if i <= 2:
            assert part[mesh] == base[mesh]
        if i == 3:
            assert 2 < len(decode(part[mesh])) < len(expected)
            assert run(part, 'lock', 'MIG pending - boot refused', 'boot') == part
        if i == 4:
            assert decode(part[mesh]) == expected
            # Simulate the first NVS page persisted, with a missing second
            # page of the contacts blob and no final blob index.
            partial = bytearray(part)
            partial[mesh.start+4096:mesh.stop] = base[mesh.start+4096:mesh.stop]
            assert b'Synthetic0' in partial[mesh] and b'Synthetic62' not in partial[mesh]
            check(run(partial, 'orphan-page'))
            print('PASS incomplete multi-page contacts', flush=True)
        final = run(part, f'resume{i}')
        check(final)
        print('PASS cold resume', i, flush=True)
    assert run(final, 'repeat', again) == final
    saved = run(base, 'save', 'MIG result: Sauvegarde NVS verifiee', 'nvs-backup')
    assert saved[mesh] == base[mesh] and saved[backup] == base[legacy]
    check(run(saved, 'from-saved'))
    conflict = base.copy()
    conflict[mesh] = (folder/'conflict.bin').read_bytes()
    refused = run(conflict, 'conflict', 'MIG result: Conflit NVS')
    assert refused[mesh] == conflict[mesh] and state(refused) == (ff, ff)
    for name, pos in [('occupied', backup.start), ('occupied-log', journal.start),
                      ('different-source', legacy.start), ('bad-backup', backup.start+32)]:
        image = bytearray(base if name.startswith('occupied') else saved)
        image[pos] ^= 1
        assert run(image, name, err) == image
    # Synthetic half-programmed journal words, in addition to the actual stops.
    for index, value in [(48, 0x5347494d), (40, pending), (44, done)]:
        image = bytearray(saved if index != 44 else final)
        struct.pack_into('<I', image, journal.start+index, value | 0xffff0000)
        check(run(image, 'torn'+str(index)))
    empty = base.copy()
    empty[legacy] = b'\xff'*0x6000
    assert run(empty, 'empty', 'MIG result: Aucune cle Meck') == empty
    print('PASS backup, conflict, damaged copy, changed source, occupied gaps, repeat, partial flags, empty, SD unchanged')
