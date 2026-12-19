<#
.SYNOPSIS
    Make a one-click Remote Desktop shortcut on the Desktop, with saved credentials.

.DESCRIPTION
    Writes a .rdp file to the Desktop and stores the login in Windows Credential
    Manager (cmdkey, TERMSRV/<host>), so double-clicking the file connects with no
    prompts. Run it in a normal (not elevated) PowerShell as the user who will
    double-click the shortcut; saved credentials are per Windows user.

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
    [switch] $Windowed
)

$ErrorActionPreference = 'Stop'

# Prompt in the console: Get-Credential's pop-up can hang or open off-screen.
$user = Read-Host "RDP username for $ComputerName"
if (-not $user) { throw 'No username entered.' }
$secure = Read-Host "RDP password for $ComputerName" -AsSecureString
$cred = [pscredential]::new($user, $secure)

$pass = $cred.GetNetworkCredential().Password
cmdkey "/generic:TERMSRV/$ComputerName" "/user:$($cred.UserName)" "/pass:$pass" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "cmdkey failed ($LASTEXITCODE)." }
Remove-Variable pass

$screenMode = if ($Windowed) { 1 } else { 2 }

$rdp = @"
full address:s:$ComputerName
username:s:$($cred.UserName)
prompt for credentials:i:0
promptcredentialonce:i:1
enablecredsspsupport:i:1
authentication level:i:2
screen mode id:i:$screenMode
use multimon:i:0
dynamic resolution:i:1
smart sizing:i:1
session bpp:i:32
redirectclipboard:i:1
audiomode:i:0
autoreconnection enabled:i:1
"@

$path = Join-Path ([Environment]::GetFolderPath('Desktop')) "$Name.rdp"
Set-Content -Path $path -Value $rdp -Encoding Unicode
Write-Host "Saved credentials for TERMSRV/$ComputerName"
Write-Host "Shortcut: $path"
