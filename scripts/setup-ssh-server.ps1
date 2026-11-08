<#
Lets her Mac reach Z Wellness through an SSH tunnel. You run this yourself, as an administrator.

What it does:
  - installs and starts Windows' own OpenSSH Server
  - key login only (no passwords), only the account named below, and only a tunnel to
    127.0.0.1:8930 (the Z Wellness backend). No other forwarding.
  - firewall: SSH open to this home network only, never the internet
  - puts the Mac's public key in that account's authorized_keys, locked to that account

Usage (in an admin PowerShell):
  powershell -ExecutionPolicy Bypass -File C:\MomLLM\scripts\setup-ssh-server.ps1 -PublicKeyFile <path to the Mac's id_ed25519.pub>
#>
param(
    [Parameter(Mandatory)] [string] $PublicKeyFile,
    [string] $Account = "mom",
    [int] $Port = 8930
)
$ErrorActionPreference = "Stop"

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw "Run this in an administrator PowerShell." }

$key = (Get-Content $PublicKeyFile -Raw).Trim()
if ($key -notmatch '^ssh-ed25519 ') { throw "Expected an ed25519 public key (the .pub file, starting with ssh-ed25519)." }
if (-not (Get-LocalUser -Name $Account -ErrorAction Ignore)) { throw "No local account named '$Account'." }

"== Installing OpenSSH Server"
$cap = Get-WindowsCapability -Online -Name "OpenSSH.Server*"
if ($cap.State -ne "Installed") { Add-WindowsCapability -Online -Name $cap.Name | Out-Null }

# sshd creates its config and host keys on first start.
Start-Service sshd
Stop-Service sshd

"== Locking down sshd_config"
$config = "$env:ProgramData\ssh\sshd_config"
Copy-Item $config "$config.before-z-wellness" -Force
$marker = "# --- Z Wellness ---"
$existing = Get-Content $config
# sshd uses the first value it sees for each setting, so ours go at the top, before any Match block.
$ours = @(
    "$marker",
    "PasswordAuthentication no",
    "KbdInteractiveAuthentication no",
    "PubkeyAuthentication yes",
    "PermitRootLogin no",
    "AllowUsers $Account",
    "AllowTcpForwarding local",
    "PermitOpen 127.0.0.1:$Port",
    "GatewayPorts no",
    "X11Forwarding no",
    "AllowAgentForwarding no",
    "PermitTunnel no",
    "MaxAuthTries 3",
    "LoginGraceTime 30",
    "# --- Z Wellness end ---"
)
$skip = $false
# Running this again replaces our block instead of adding a second one.
$rest = foreach ($line in $existing) {
    if ($line -eq $marker) { $skip = $true; continue }
    if ($line -eq "# --- Z Wellness end ---") { $skip = $false; continue }
    if ($skip) { continue }
    $line
}
Set-Content -Path $config -Value ($ours + $rest) -Encoding ascii

"== Adding the Mac's key for $Account"
$profile = (Get-CimInstance Win32_UserProfile | Where-Object { $_.LocalPath -like "*\$Account" }).LocalPath
if (-not $profile) { throw "Sign in to '$Account' once so Windows creates its profile folder, then run this again." }
$sshDir = Join-Path $profile ".ssh"
New-Item -ItemType Directory -Force $sshDir | Out-Null
$keys = Join-Path $sshDir "authorized_keys"
Set-Content -Path $keys -Value $key -Encoding ascii
# sshd refuses keys files that other accounts can write.
icacls $keys /inheritance:r /grant "${Account}:F" /grant "SYSTEM:F" /grant "Administrators:F" | Out-Null

"== Firewall: home network only"
Get-NetFirewallRule -Name "OpenSSH-Server-In-TCP" -ErrorAction Ignore | Disable-NetFirewallRule
Remove-NetFirewallRule -Name "Z-Wellness-SSH" -ErrorAction Ignore
New-NetFirewallRule -Name "Z-Wellness-SSH" -DisplayName "Z Wellness SSH (home network only)" -Direction Inbound `
    -Protocol TCP -LocalPort 22 -RemoteAddress LocalSubnet -Profile Private -Action Allow | Out-Null

"== Starting sshd"
& "$env:SystemRoot\System32\OpenSSH\sshd.exe" -t
if ($LASTEXITCODE -ne 0) { throw "sshd_config check failed. The original is at $config.before-z-wellness" }
Set-Service sshd -StartupType Automatic
Start-Service sshd

$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.PrefixOrigin -in "Dhcp", "Manual" -and $_.IPAddress -notlike "169.*" } |
    Select-Object -First 1).IPAddress
""
"Done. On the Mac, run open-z-wellness.command with this PC's address: $ip"
$public = Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq "Public" }
foreach ($net in $public) {
    ""
    Write-Host "This PC's '$($net.InterfaceAlias)' network is marked Public, so the firewall will block the Mac." -ForegroundColor Yellow
    Write-Host "If it's your home network, mark it Private (Settings > Network & internet > $($net.InterfaceAlias) > Network profile type)," -ForegroundColor Yellow
    Write-Host "or run:  Set-NetConnectionProfile -InterfaceAlias '$($net.InterfaceAlias)' -NetworkCategory Private" -ForegroundColor Yellow
}
