[CmdletBinding()]
param(
    # Accept either the full path to python.exe or the root of a portable Python install.
    [string]$PythonPath,
    # Optional: install the development crypto dependency and offline Lab scientific stack.
    [switch]$InstallLabDependencies
)

$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Here
Set-Location $Root

function Resolve-ChronAuraPython {
    param([Parameter(Mandatory = $true)][string]$Candidate)

    $Value = [Environment]::ExpandEnvironmentVariables($Candidate.Trim().Trim('"'))
    if ([string]::IsNullOrWhiteSpace($Value)) { return $null }

    if (Test-Path -LiteralPath $Value -PathType Container) {
        $Possible = @(
            (Join-Path $Value 'python.exe'),
            (Join-Path $Value 'Scripts\python.exe')
        )
        foreach ($Path in $Possible) {
            if (Test-Path -LiteralPath $Path -PathType Leaf) {
                return (Get-Item -LiteralPath $Path).FullName
            }
        }
        return $null
    }

    if (Test-Path -LiteralPath $Value -PathType Leaf) {
        $Item = Get-Item -LiteralPath $Value
        if ($Item.Name -ieq 'python.exe') { return $Item.FullName }
    }
    return $null
}

# Priority: explicit parameter, CHRONAURA_PYTHON, the user's WinPython
# portable installation, project .venv, then python.exe found on PATH.
$Python = $null
$ExplicitPython = $null
if (-not [string]::IsNullOrWhiteSpace($PythonPath)) {
    $ExplicitPython = $PythonPath
} elseif (-not [string]::IsNullOrWhiteSpace($env:CHRONAURA_PYTHON)) {
    $ExplicitPython = $env:CHRONAURA_PYTHON
}

if ($ExplicitPython) {
    $Python = Resolve-ChronAuraPython -Candidate $ExplicitPython
    if (-not $Python) {
        throw "Python indicato ma non trovato: '$ExplicitPython'. Passare python.exe oppure la cartella che lo contiene."
    }
} else {
    $Candidates = @(
        'D:\RAFFAELE\STRUMENTI SVILUPPO\WPy64\python-3.12.4.amd64',
        (Join-Path $Root '.venv\Scripts\python.exe')
    )
    foreach ($Candidate in $Candidates) {
        $Python = Resolve-ChronAuraPython -Candidate $Candidate
        if ($Python) { break }
    }

    if (-not $Python) {
        $Command = Get-Command 'python.exe' -ErrorAction SilentlyContinue
        if ($Command -and $Command.Source -and $Command.Source -notmatch '\\WindowsApps\\') {
            $Python = Resolve-ChronAuraPython -Candidate $Command.Source
        }
    }
}

if (-not $Python) {
    throw @'
Interprete Python non trovato.
Percorso portable atteso:
D:\RAFFAELE\STRUMENTI SVILUPPO\WPy64\python-3.12.4.amd64\python.exe
In alternativa avviare così:
  .\studio\run_studio.ps1 -PythonPath "D:\percorso\python.exe"
Oppure impostare CHRONAURA_PYTHON prima dell'avvio.
Non è obbligatorio creare una .venv.
'@
}

$VersionText = & $Python -c "import sys; print('%d.%d.%d' % sys.version_info[:3])" 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "L'interprete Python non è avviabile: $Python`n$VersionText"
}
try { $PythonVersion = [version]$VersionText.ToString().Trim() }
catch { throw "Versione Python non riconosciuta da '$Python': $VersionText" }
if ($PythonVersion -lt [version]'3.11.0') {
    throw "ChronAura Studio richiede Python 3.11 o superiore; trovato $PythonVersion in '$Python'."
}

$env:CHRONAURA_PYTHON = $Python
$env:CHRONAURA_LAB_DEVELOPMENT_MODE = '1'
if ([string]::IsNullOrWhiteSpace($env:CHRONAURA_STUDIO_HOST)) { $env:CHRONAURA_STUDIO_HOST = '127.0.0.1' }
if ([string]::IsNullOrWhiteSpace($env:CHRONAURA_STUDIO_PORT)) { $env:CHRONAURA_STUDIO_PORT = '8073' }
if ([string]::IsNullOrWhiteSpace($env:CHRONAURA_LAB_WORKSPACE)) { $env:CHRONAURA_LAB_WORKSPACE = Join-Path $Root '.dev-state\lab' }
if ([string]::IsNullOrWhiteSpace($env:CHRONAURA_DATA_DIR)) { $env:CHRONAURA_DATA_DIR = Join-Path $Root '.dev-state' }
if ([string]::IsNullOrWhiteSpace($env:CHRONAURA_ENGINE_LAB_LOCK)) { $env:CHRONAURA_ENGINE_LAB_LOCK = Join-Path $env:CHRONAURA_DATA_DIR 'runtime\engine-lab.lock' }

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $env:CHRONAURA_ENGINE_LAB_LOCK) | Out-Null
New-Item -ItemType Directory -Force -Path $env:CHRONAURA_LAB_WORKSPACE | Out-Null

if ($InstallLabDependencies) {
    & $Python -m pip --version
    if ($LASTEXITCODE -ne 0) {
        throw "pip non è disponibile in '$Python'. Usa una distribuzione WinPython con pip oppure installalo nell'ambiente portable."
    }
    Write-Host 'Installazione dipendenze Studio e Virtual DAC Lab...' -ForegroundColor Cyan
    & $Python -m pip install -r (Join-Path $Root 'requirements-dev.txt') -r (Join-Path $Root 'requirements-virtual-dac-lab.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Installazione dipendenze non riuscita.' }
}

Write-Host "ChronAura Studio 2.3.0 RC3 ALPHA" -ForegroundColor Cyan
Write-Host "Python: $Python ($PythonVersion)"
Write-Host "URL: http://$($env:CHRONAURA_STUDIO_HOST):$($env:CHRONAURA_STUDIO_PORT)"
Write-Host 'Per interrompere Studio premere CTRL+C.' -ForegroundColor DarkGray

& $Python (Join-Path $Here 'server.py')
$StudioExitCode = $LASTEXITCODE
if ($null -eq $StudioExitCode) { $StudioExitCode = 0 }
exit $StudioExitCode
