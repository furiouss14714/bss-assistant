$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Out = Join-Path $Root 'dist'
$Work = Join-Path $Root 'build'
$VersionPayload = (Join-Path $Root 'version.txt') + ';version'
New-Item -ItemType Directory -Force -Path $Out, $Work | Out-Null
$AppPayload = (Join-Path $Out 'BSS AI Companion.exe') + ';app'
python -m PyInstaller --noconfirm --clean --onefile --windowed --name 'BSS AI Companion' --distpath $Out --workpath (Join-Path $Work 'app') --specpath $Work --collect-all vosk --collect-all _sounddevice_data --add-data $VersionPayload (Join-Path $Root 'bss_companion.py')
python -m PyInstaller --noconfirm --clean --onefile --windowed --name 'BSS AI Companion Setup' --distpath $Out --workpath (Join-Path $Work 'setup') --specpath $Work --add-data $AppPayload --add-data $VersionPayload (Join-Path $Root 'setup_installer.py')

