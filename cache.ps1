[CmdletBinding()]
param([string]$CodexHome, [string]$Workspace, [switch]$Clear)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
Invoke-BridgeManager 'cache' $PSBoundParameters
