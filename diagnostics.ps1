[CmdletBinding()]
param(
    [string]$CodexHome,
    [string]$Model, [string]$OllamaHost
)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
Invoke-BridgeManager 'diagnostics' $PSBoundParameters
