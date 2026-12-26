[CmdletBinding(DefaultParameterSetName='read')]
param(
    [string]$CodexHome,
    [string]$Workspace, [string]$CodexPath,
    [ValidateSet('smart','max','hybrid')][string]$Mode,
    [string]$Model, [string]$OllamaHost, [int]$Context, [int]$Workers, [int]$TimeoutSec,
    [ValidateSet('elevated','unelevated')][string]$WindowsSandbox,
    [Parameter(ParameterSetName='write')][switch]$AllowWrite,
    [Parameter(ParameterSetName='read')][switch]$ReadOnly,
    [switch]$InstallMissing, [switch]$DryRun
)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
Invoke-BridgeManager 'install' $PSBoundParameters
