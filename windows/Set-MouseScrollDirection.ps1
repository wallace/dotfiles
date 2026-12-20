<#
.SYNOPSIS
    Set mouse wheel scroll direction (natural / Mac-style or traditional) on Windows.

.DESCRIPTION
    Windows has no Settings switch for mouse scroll direction (only touchpads get
    one). The direction is the per-device FlipFlopWheel / FlipFlopHScroll registry
    values under HKLM:\SYSTEM\CurrentControlSet\Enum\<device>\Device Parameters.

    This sets them for every mouse that is connected now, or only those whose
    name or instance ID matches -Filter. Run it from an elevated PowerShell with
    the mouse connected, then switch the mouse off and on again (or sign out and
    back in) for the change to take effect.

    A Magic Mouse needs a scrolling driver first (Apple's Boot Camp driver or
    Magic Utilities); Windows' built-in driver handles clicks only.

.PARAMETER Direction
    Natural (content follows your finger, like macOS) or Traditional (Windows default).

.PARAMETER Filter
    Optional wildcard matched against each mouse's FriendlyName and InstanceId,
    e.g. '*004C*' (Apple's Bluetooth vendor ID) to touch only Apple mice.

.EXAMPLE
    .\Set-MouseScrollDirection.ps1                       # natural, all mice
.EXAMPLE
    .\Set-MouseScrollDirection.ps1 -Filter '*004C*'      # natural, Apple mice only
.EXAMPLE
    .\Set-MouseScrollDirection.ps1 -Direction Traditional  # undo
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateSet('Natural', 'Traditional')]
    [string]$Direction = 'Natural',

    [string]$Filter = '*'
)

$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error 'Run this from PowerShell opened with "Run as administrator".'
    exit 1
}

$value = if ($Direction -eq 'Natural') { 1 } else { 0 }

$mice = Get-PnpDevice -Class Mouse -PresentOnly |
    Where-Object { $_.FriendlyName -like $Filter -or $_.InstanceId -like $Filter }

if (-not $mice) {
    Write-Warning "No connected mouse matches '$Filter'. Is it paired and on?"
    exit 1
}

foreach ($mouse in $mice) {
    $key = "HKLM:\SYSTEM\CurrentControlSet\Enum\$($mouse.InstanceId)\Device Parameters"
    if (-not (Test-Path $key)) {
        Write-Verbose "Skipping $($mouse.InstanceId): no Device Parameters key"
        continue
    }
    if ($PSCmdlet.ShouldProcess("$($mouse.FriendlyName) [$($mouse.InstanceId)]", "Set scroll $Direction")) {
        Set-ItemProperty -Path $key -Name FlipFlopWheel   -Value $value -Type DWord
        Set-ItemProperty -Path $key -Name FlipFlopHScroll -Value $value -Type DWord
        Write-Host "$Direction : $($mouse.FriendlyName)  [$($mouse.InstanceId)]"
    }
}

Write-Host 'Done. Switch the mouse off and on (or sign out and back in) to apply.' -ForegroundColor Green
