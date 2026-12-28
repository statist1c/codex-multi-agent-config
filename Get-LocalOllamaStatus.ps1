[CmdletBinding()]
param([string]$CodexHome)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
$PSBoundParameters['Operation'] = 'status'
Invoke-BridgeManager 'server' $PSBoundParameters
