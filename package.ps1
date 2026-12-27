$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Out = Join-Path $Root 'dist'
$Work = Join-Path $Root 'build'
New-Item -ItemType Directory -Force -Path $Out, $Work | Out-Null
python -m PyInstaller --noconfirm --clean --onefile --windowed --name 'BSS AI Companion' --distpath $Out --workpath (Join-Path $Work 'app') --specpath $Work (Join-Path $Root 'bss_companion.py')
python -m PyInstaller --noconfirm --clean --onefile --windowed --name 'BSS AI Companion Setup' --distpath $Out --workpath (Join-Path $Work 'setup') --specpath $Work --add-data ((Join-Path $Out 'BSS AI Companion.exe') + ';app') (Join-Path $Root 'setup_installer.py')

