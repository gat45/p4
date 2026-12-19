@echo off
setlocal
cd /d "%~dp0"
set "PORT=%~1"
if "%PORT%"=="" set /p PORT=Port COM (ex: COM4): 
if "%PORT%"=="" (echo Aucun port donne. & exit /b 1)
echo == Verification de la puce ==
python -m esptool --chip esp32p4 -p %PORT% chip_id || exit /b 1
if not exist backup_%PORT%.bin (
  echo == Sauvegarde de la flash 16 Mo vers backup_%PORT%.bin ==
  python -m esptool --chip esp32p4 -p %PORT% -b 460800 read_flash 0 0x1000000 backup_%PORT%.bin || exit /b 1
)
echo == Flash du firmware ORBE vocal (bootloader, partition, application) ==
python -m esptool --chip esp32p4 -p %PORT% -b 460800 --before default_reset --after hard_reset write_flash --flash_mode dout --flash_freq 80m --flash_size 16MB 0x2000 bootloader.bin 0x8000 partition-table.bin 0x10000 lang_p4.bin || exit /b 1
echo == Flash termine. Ouvrir : idf.py -p %PORT% monitor ==
endlocal
