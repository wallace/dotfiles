<#
.SYNOPSIS
    Make a one-click Remote Desktop shortcut on the Desktop, with saved credentials.

.DESCRIPTION
    Creates a Desktop shortcut (.lnk) that runs `mstsc /v:<host>` and stores the
    login in Windows Credential Manager (cmdkey, TERMSRV/<host>), so
    double-clicking it connects with no prompts. Run it in a normal (not
    elevated) PowerShell as the user who will double-click the shortcut; saved
    credentials are per Windows user.

    Why a .lnk and not a .rdp file: since the April 2026 security update
    (CVE-2026-26151), opening an unsigned .rdp file shows a "Caution: Unknown
    remote connection" dialog every time, with no way to dismiss it for good.
    Launching mstsc with /v does not go through that dialog.

    Display, clipboard and audio settings come from mstsc's default profile
    (Documents\Default.rdp). To change them, open Remote Desktop Connection,
    set them under Show Options, and click Save.

    For a GNOME Remote Desktop host, the credentials are the RDP username and
    password set with `grdctl rdp set-credentials`, not the Linux account.

    The first connection still shows a certificate warning for a self-signed
    server certificate: tick "Don't ask me again for connections to this
    computer" and it will not come back unless the certificate changes.

.PARAMETER ComputerName
    Host name or IP to connect to (e.g. a Tailscale MagicDNS name or 100.x address).

.PARAMETER Name
    File name for the shortcut, without extension. Defaults to ComputerName.

.PARAMETER Windowed
    Open in a window instead of full screen.

.PARAMETER ResetCredentials
    Prompt for the login even if one is already saved for this host.

.EXAMPLE
    .\New-RdpShortcut.ps1 -ComputerName myhost
.EXAMPLE
    .\New-RdpShortcut.ps1 -ComputerName 100.64.0.10 -Name 'Home desktop' -Windowed
.EXAMPLE
    cmdkey /delete:TERMSRV/myhost     # forget the saved login
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $ComputerName,
    [string] $Name = $ComputerName,
    [switch] $Windowed,
    [switch] $ResetCredentials
)

$ErrorActionPreference = 'Stop'
$target = "TERMSRV/$ComputerName"

$saved = (cmdkey "/list:$target" | Out-String) -match [regex]::Escape($target)
if ($saved -and -not $ResetCredentials) {
    Write-Host "Using the login already saved for $target (-ResetCredentials to change it)"
} else {
    # Prompt in the console: Get-Credential's pop-up can hang or open off-screen.
    $user = Read-Host "RDP username for $ComputerName"
    if (-not $user) { throw 'No username entered.' }
    $secure = Read-Host "RDP password for $ComputerName" -AsSecureString
    $pass = [pscredential]::new($user, $secure).GetNetworkCredential().Password
    cmdkey "/generic:$target" "/user:$user" "/pass:$pass" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "cmdkey failed ($LASTEXITCODE)." }
    Remove-Variable pass
    Write-Host "Saved credentials for $target"
}

$desktop = [Environment]::GetFolderPath('Desktop')
$path = Join-Path $desktop "$Name.lnk"
$mstscArgs = "/v:$ComputerName" + $(if ($Windowed) { '' } else { ' /f' })

$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$shortcut.TargetPath = Join-Path $env:windir 'System32\mstsc.exe'
$shortcut.Arguments = $mstscArgs
$shortcut.IconLocation = (Join-Path $env:windir 'System32\mstsc.exe') + ',0'
$shortcut.Description = "Remote Desktop to $ComputerName"
$shortcut.Save()
Write-Host "Shortcut: $path"

# A .rdp from an earlier version of this script would trigger the warning dialog.
$oldRdp = Join-Path $desktop "$Name.rdp"
if (Test-Path $oldRdp) {
    Remove-Item $oldRdp
    Write-Host "Removed old $oldRdp"
}
