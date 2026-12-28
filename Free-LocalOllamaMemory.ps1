[CmdletBinding()]
param([string]$CodexHome)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
$PSBoundParameters['Operation'] = 'free'
Invoke-BridgeManager 'server' $PSBoundParameters
