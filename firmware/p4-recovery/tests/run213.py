"""Run against the generated guest, without any board or network access."""
from pathlib import Path
import tempfile,subprocess as sp,sys
out=Path(sys.argv[1]).resolve()
mesh=Path(sys.argv[2]).resolve()/'components/meshcore'
here=Path(__file__).parent.resolve()
r214=(out/'probe214.hpp').is_file()
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp)
    for name in ['Arduino.h','arduino_compat.h','arduino_cpp_bus_driver_library.h']:
        (t/name).touch()
    driver=(out/'esp_at.cpp').read_text(encoding='utf8')
    (t/'rx_body.inc').write_text(driver[driver.index('bool Esp_At::receive_packet(std::vector'):driver.index('bool Esp_At::receive_packet(uint8_t')],encoding='utf8')
    cases=['rx213','async213','slot212_host','at212_host']
    if r214:
        begin=driver[driver.index('    bool Esp_At::begin('):driver.index('    bool Esp_At::set_sleep')]
        (t/'begin.inc').write_text(begin,encoding='utf8')
        cases.append('probe214')
    for case in cases:
        source=(here/(case+'.cpp')).read_text().replace('../guest/r212.hpp','r212.hpp')
        if case=='at212_host':
            source=source.replace('elapsed==30','elapsed==540' if r214 else 'elapsed==40')
        if r214 and case=='slot212_host':
            source=source.replace('../guest/sdio212.inc','slot214.inc')
            source=source.replace('bool continuous=false','bool wrongClock=false; bool continuous=false')
            source=source.replace('real_freq_khz=h->max_freq_khz','real_freq_khz=wrongClock?1000:h->max_freq_khz')
            (t/'slot_mock.inc').write_text(source[:source.index('int main()')],encoding='utf8')
        else:
            source=source.replace('../guest/sdio212.inc',str((here.parent/'guest/sdio212.inc').as_posix()))
        (t/'run.cpp').write_text(source,encoding='utf8')
        exe=t/'test.exe'
        sp.run(['g++','-std=c++17','-O2','-I',str(out),'-I',str(t),'-I',str(mesh),str(t/'run.cpp'),'-o',str(exe)],check=True)
        sp.run([str(exe)],check=True)
        print('PASS',case,flush=True)
if not r214: sp.run([sys.executable,str(here/'handshake212.py'),str(out),'g++'],check=True)
