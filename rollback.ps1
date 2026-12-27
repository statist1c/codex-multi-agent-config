[CmdletBinding()]
param(
    [string]$CodexHome,
    [string]$Backup, [switch]$DryRun
)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
Invoke-BridgeManager 'rollback' $PSBoundParameters
