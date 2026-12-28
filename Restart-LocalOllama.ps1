[CmdletBinding()]
param([string]$CodexHome)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
$PSBoundParameters['Operation'] = 'restart'
Invoke-BridgeManager 'server' $PSBoundParameters
