[CmdletBinding()]
param([string]$CodexHome)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
$PSBoundParameters['Operation'] = 'stop'
Invoke-BridgeManager 'server' $PSBoundParameters
