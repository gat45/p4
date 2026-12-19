param([string]$Meck,[string]$Custom,[string]$Recovery,[switch]$LiveCatalog)
$ErrorActionPreference='Stop'
$mb="$env:IDF_PATH/components/mbedtls/mbedtls"
$d=New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("r1-"+[guid]::NewGuid()))
clang -O2 "-I$mb/include" -c "$mb/library/sha256.c" -o "$d/sha.o"
if($LASTEXITCODE){throw "sha256"}
$flags=@()
if ($LiveCatalog) { $flags+='-DP4_PREVIEW_LIVE' }
clang++ @flags -std=c++17 -O2 "-I$mb/include" "$PSScriptRoot/host.cpp" "$d/sha.o" -o "$d/test.exe"
if($LASTEXITCODE){throw "host compile"}
$images=@($Meck,$Custom,$Recovery) | ForEach-Object {(Resolve-Path $_).Path}
Push-Location $d
try {
    & ./test.exe @images
    if($LASTEXITCODE){throw "host test"}
} finally { Pop-Location }
