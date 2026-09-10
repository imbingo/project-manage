param([string]$Compiler = "", [switch]$SkipBuild)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root "..\.venv\Scripts\python.exe"
if (!(Test-Path $Python)) { & python (Join-Path $Root "bootstrap.py") --prepare }
else { & $Python (Join-Path $Root "bootstrap.py") --prepare }
if ($LASTEXITCODE -ne 0) { throw "Dependency preparation failed." }
Push-Location $Root
$BuildPath = $env:PATH
try {
    # Do not collect unrelated DLLs from PDF/image tools on the host PATH.
    $PythonRoot = & $Python -c "import sys; print(sys.base_prefix)"
    $env:PATH = "$env:WINDIR\System32;$env:WINDIR;$PythonRoot;$PythonRoot\DLLs"
    $Version = & $Python -c "from src.models import APP_VERSION; print(APP_VERSION)"
    $Number = $Version.Replace("Project_Manage_LocalV", "")
    $IconPath = Join-Path $Root "assets\project_manage.ico"
    if (!$SkipBuild) {
        & $Python -m PyInstaller --noconfirm --clean --windowed --onefile --name $Version --icon $IconPath --add-data "assets;assets" main.py
        if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }
    }
    if (!$Compiler) {
        $Candidates = @(
            (Join-Path $Root "build\tools\inno\ISCC.exe"),
            "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
            "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
        )
        $Compiler = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if (!$Compiler) { throw "Install Inno Setup 6 or pass -Compiler <ISCC.exe>." }
    & $Compiler "/DAppVersion=$Number" "/DArtifactName=$Version" (Join-Path $Root "installer.iss")
    if ($LASTEXITCODE -ne 0) { throw "Setup compilation failed." }
    $Setup = Join-Path $Root "dist\${Version}_Setup.exe"
    Get-FileHash -Algorithm SHA256 $Setup | Format-List
} finally {
    $env:PATH = $BuildPath
    Pop-Location
}
