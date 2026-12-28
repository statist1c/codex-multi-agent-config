[CmdletBinding(DefaultParameterSetName='read')]
param(
    [string]$CodexHome,
    [string]$AddWorkspace, [string]$RemoveWorkspace, [switch]$ListWorkspaces,
    [ValidateSet('auto','low','medium','high')][string]$Reasoning,
    [string[]]$Profiles,
    [int]$KeepAlive, [int]$Corrections,
    [switch]$Tools, [switch]$NoTools, [switch]$Sessions, [switch]$NoSessions,
    [string]$Workspace, [string]$CodexPath,
    [ValidateSet('smart','max','hybrid')][string]$Mode,
    [string]$Model, [string]$ModelsDir, [string]$OllamaHost, [int]$Context, [int]$Workers, [int]$TimeoutSec,
    [ValidateSet('elevated','unelevated','mxc')][string]$WindowsSandbox,
    [Parameter(ParameterSetName='write')][switch]$AllowWrite,
    [Parameter(ParameterSetName='read')][switch]$ReadOnly,
    [switch]$Production, [switch]$InstallMissing, [switch]$DryRun
)
. (Join-Path $PSScriptRoot 'Bridge.ps1')
Invoke-BridgeManager 'install' $PSBoundParameters
