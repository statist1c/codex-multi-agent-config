[CmdletBinding()]
param(
    [string]$CodexHome,
    [string]$Model, [string]$OllamaHost, [int[]]$Contexts, [switch]$Suite,
    [ValidateSet("low","medium","high")][string[]]$Retrieval
)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
Invoke-BridgeManager 'benchmark' $PSBoundParameters
