Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Install-BridgeDependency([string]$Package) {
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw "WinGet unavailable. Install $Package manually and retry."
    }
    & winget.exe install --exact --id $Package --source winget
    if ($LASTEXITCODE -ne 0) { throw "WinGet failed for $Package" }
}

function Find-BridgePython {
    foreach ($candidate in @('python.exe','py.exe','python3','python')) {
        $app = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if (-not $app -or $app.Source -match '\\Microsoft\\WindowsApps\\python(3)?\.exe$') { continue }
        $prefix = @()
        if ($candidate -eq 'py.exe') { $prefix += '-3' }
        $binary = & $app.Source @prefix -I -S -c 'import sys,base64; print(base64.b64encode(sys.executable.encode()).decode()) if sys.version_info >= (3,11) else None'
        if ($LASTEXITCODE -eq 0 -and $binary) {
            return [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($binary))
        }
    }
}

function Invoke-BridgeManager([string]$Action, [hashtable]$Options) {
    $install = $Options['InstallMissing'] -and -not $Options['DryRun']
    $python = Find-BridgePython
    if (-not $python) {
        if ($install) { Install-BridgeDependency 'Python.Python.3.13' }
        throw 'Python 3.11+ required. Use install.ps1 -InstallMissing or install manually, reopen PowerShell and retry.'
    }
    if ($Action -eq 'install' -and -not $Options['ListWorkspaces']) {
        $found = & $python -I -B -S (Join-Path $PSScriptRoot 'manage.py') prerequisites
        if ($LASTEXITCODE -ne 0) { throw 'Prerequisite discovery failed.' }
        $found = $found | ConvertFrom-Json
        foreach ($package in @('OpenAI.Codex','Ollama.Ollama')) {
            if ($package -eq 'OpenAI.Codex' -and ($found.codex -or $Options['CodexPath'])) { continue }
            if ($package -eq 'Ollama.Ollama' -and $found.ollama) { continue }
            if ($install) {
                Install-BridgeDependency $package
                Write-Host 'If PATH changed, reopen PowerShell and retry.'
            } else {
                Write-Host "$package not found. Use -InstallMissing to install via WinGet."
            }
        }
    }
    $arguments = @('-I','-B','-S',(Join-Path $PSScriptRoot 'manage.py'),$Action)
    $keys = @{CodexHome='home'; Workspace='workspace'; CodexPath='codex'; Mode='mode';
        AddWorkspace='add-workspace'; RemoveWorkspace='remove-workspace'; Reasoning='reasoning';
        Corrections='corrections'; KeepAlive='keep-alive'; Model='model'; Context='context'; Workers='workers'; TimeoutSec='timeout';
        Operation='operation'; ModelsDir='models-dir'; OllamaHost='host'; Backup='backup'; WindowsSandbox='windows-sandbox'}
    foreach ($key in $keys.Keys) {
        if ($Options.ContainsKey($key)) {
            $value = [string]$Options[$key]
            if ($key -in @('Mode', 'WindowsSandbox', 'Reasoning')) { $value = $value.ToLowerInvariant() }
            $arguments += @("--$($keys[$key])", $value)
        }
    }
    if ($Options['Clear']) { $arguments += '--clear' }
    if ($Options['DryRun']) { $arguments += '--dry-run' }
    if ($Options['Production']) { $arguments += '--production' }
    if ($Options['AllowWrite']) { $arguments += '--allow-write' }
    if ($Options['ReadOnly']) { $arguments += '--no-allow-write' }
    if ($Options['ListWorkspaces']) { $arguments += '--list-workspaces' }
    foreach ($flag in @('Tools','Sessions')) {
        if ($Options[$flag] -and $Options["No$flag"]) { throw "Conflicting $flag switches" }
        if ($Options[$flag]) { $arguments += "--$($flag.ToLowerInvariant())" }
        if ($Options["No$flag"]) { $arguments += "--no-$($flag.ToLowerInvariant())" }
    }
    if ($Options['Profiles']) { $arguments += '--profiles'; $arguments += $Options['Profiles'] }
    if ($Options['Retrieval']) { $arguments += '--retrieval'; $arguments += $Options['Retrieval'] }
    if ($Options['Suite']) { $arguments += '--suite' }
    if ($Options['Contexts']) { $arguments += '--contexts'; $arguments += $Options['Contexts'] }
    $encoding = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
        & $python @arguments
        if ($LASTEXITCODE -ne 0) { throw "Bridge $Action failed ($LASTEXITCODE)." }
    } finally {
        [Console]::OutputEncoding = $encoding
    }
}
