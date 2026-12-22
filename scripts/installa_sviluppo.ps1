<#
.SYNOPSIS
Prepara Windows 10 o 11 per sviluppare Bardloop: uv, Node.js e Pure Data con winget, poi le
dipendenze del progetto e Chromium per le prove dell'interfaccia.

.DESCRIPTION
Da una finestra PowerShell, nella cartella del progetto:

    powershell -ExecutionPolicy Bypass -File scripts\installa_sviluppo.ps1

  -Prova   stampa i comandi senza eseguirli
  -Si      non aspetta Invio prima dei comandi che chiedono il permesso di amministratore

Node.js e Pure Data hanno un installer che apre la finestra di Windows «Vuoi consentire a questa
app di apportare modifiche?»: lo script lo dice prima, e non ne esegue nessuno di nascosto.
uv si installa solo per il tuo utente. Se Pure Data non si installa con winget, lo script usa la
stessa via della CI (packaging\prepara_pd.py), che non chiede permessi, e imposta PD_BIN.
#>
param(
    [switch]$Prova,
    [switch]$Si
)

$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

# stampa il comando e lo esegue (tranne con -Prova); si ferma se fallisce
function Invoke-Step {
    $command = $args[0]
    $rest = @()
    if ($args.Count -gt 1) { $rest = $args[1..($args.Count - 1)] }
    Write-Host ('  > ' + $command + ' ' + ($rest -join ' '))
    if ($Prova) { return }
    & $command @rest
    if ($LASTEXITCODE -ne 0) {
        throw ('Comando fallito (codice ' + $LASTEXITCODE + '): ' + $command + ' ' + ($rest -join ' '))
    }
}

# annuncia un passo che chiede il permesso di amministratore e aspetta Invio
function Confirm-Admin([string]$What) {
    Write-Host ''
    Write-Host $What
    Write-Host 'Windows mostrerà la finestra «Vuoi consentire a questa app di apportare modifiche?»: premi Sì.'
    if (-not $Si -and -not $Prova -and [Environment]::UserInteractive) {
        Read-Host 'Premi Invio per continuare, Ctrl+C per annullare' | Out-Null
    }
}

# winget aggiorna il PATH di sistema, ma non quello di questa finestra
function Update-SessionPath {
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = $machine + ';' + $user
}

function Test-Command([string]$Name) {
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

# la stessa ricerca di lettore.engine.process.find_pd (senza il Pd dentro l'app)
function Find-Pd {
    if ($env:PD_BIN -and (Test-Path $env:PD_BIN)) { return $env:PD_BIN }
    foreach ($root in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($root) {
            $candidate = Join-Path $root 'Pd\bin\pd.exe'
            if (Test-Path $candidate) { return $candidate }
        }
    }
    return $null
}

if (-not $Prova -and -not (Test-Command 'winget')) {
    throw 'winget non c''è: installa «Programma di installazione app» dal Microsoft Store, poi rilancia lo script.'
}

# --- uv (solo per il tuo utente, niente permessi) ------------------------------------------------

if (-not (Test-Command 'uv')) {
    Write-Host ''
    Write-Host 'Installo uv con winget (solo per il tuo utente).'
    Invoke-Step winget install --id=astral-sh.uv -e --accept-package-agreements --accept-source-agreements
    Update-SessionPath
} else {
    Write-Host 'uv c''è già: niente da installare.'
}

# --- Node.js LTS (con npm) -----------------------------------------------------------------------

if (-not ((Test-Command 'node') -and (Test-Command 'npm'))) {
    Confirm-Admin 'Installo Node.js LTS con winget.'
    Invoke-Step winget install --id=OpenJS.NodeJS.LTS -e --accept-package-agreements --accept-source-agreements
    Update-SessionPath
} else {
    Write-Host 'Node.js e npm ci sono già: niente da installare.'
}

# --- Pure Data 0.56-5 ----------------------------------------------------------------------------

if (-not (Find-Pd)) {
    Confirm-Admin 'Installo Pure Data 0.56-5 con winget (in Program Files).'
    try {
        Invoke-Step winget install --id MillerPuckette.PureData --version 0.56-5 -e --accept-package-agreements --accept-source-agreements
    } catch {
        Write-Host ('winget non è riuscito con Pure Data: ' + $_.Exception.Message)
    }
    Update-SessionPath
    if (-not $Prova -and -not (Find-Pd)) {
        # la via della CI: lo zip ufficiale, con l'impronta controllata, senza permessi di amministratore
        $work = Join-Path $env:LOCALAPPDATA 'Bardloop-dev\pd'
        Write-Host ''
        Write-Host ('Pure Data non c''è ancora: lo preparo come fa la CI in ' + $work + ' (senza permessi di amministratore).')
        if (Test-Path $work) { throw ('La cartella ' + $work + ' esiste già: cancellala e rilancia.') }
        Write-Host '  > uv run --no-project python packaging\prepara_pd.py windows <cartella>'
        $root = (& uv run --no-project python packaging\prepara_pd.py windows $work | Select-Object -Last 1).Trim()
        if ($LASTEXITCODE -ne 0) { throw 'packaging\prepara_pd.py è fallito.' }
        $pd = Join-Path $root 'bin\pd.exe'
        [Environment]::SetEnvironmentVariable('PD_BIN', $pd, 'User')
        $env:PD_BIN = $pd
        Write-Host ('Impostato PD_BIN (solo per il tuo utente): ' + $pd)
    }
} else {
    Write-Host 'Pure Data c''è già: niente da installare.'
}

# --- dipendenze del progetto ---------------------------------------------------------------------

Write-Host ''
Write-Host 'Dipendenze del progetto'
Invoke-Step uv sync
Invoke-Step npm ci --prefix frontend
Invoke-Step uv run --with playwright playwright install chromium

Write-Host ''
Write-Host 'Controllo finale:'
Invoke-Step uv run python scripts\doctor.py
