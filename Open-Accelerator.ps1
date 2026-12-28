[CmdletBinding()]
param([string]$CodexHome)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
$PSBoundParameters['Operation'] = 'panel'
Invoke-BridgeManager 'server' $PSBoundParameters
