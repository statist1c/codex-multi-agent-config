[CmdletBinding()]
param(
    [string]$CodexHome,
    [switch]$DryRun
)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
Invoke-BridgeManager 'uninstall' $PSBoundParameters
