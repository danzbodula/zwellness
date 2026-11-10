<#
Lets her Mac, and the developer's laptop, reach Z Wellness through an SSH tunnel. You run this yourself,
as an administrator.

What it does:
  - installs and starts Windows' own OpenSSH Server
  - key login only (no passwords), only the account named below, and only a tunnel to
    127.0.0.1:8930 (the Z Wellness backend). No other forwarding, no shell, no file transfer.
  - firewall: SSH open to this home network only, never the internet. With -Tailscale, also open to
    devices on your tailnet, through the Tailscale adapter only.
  - adds a device's public key to that account's authorized_keys, locked to that account and to the tunnel.
    Keys already there are kept, and are made tunnel-only too.

Usage (in an admin PowerShell):
  powershell -ExecutionPolicy Bypass -File C:\MomLLM\scripts\setup-ssh-server.ps1 -PublicKeyFile <device's .pub file>
  powershell -ExecutionPolicy Bypass -File C:\MomLLM\scripts\setup-ssh-server.ps1 -PublicKeyFile <laptop's .pub file> -Tailscale

Run it once per device. Without -PublicKeyFile it only re-applies the settings to the keys already there.
#>
param(
    [string] $PublicKeyFile,
    [string] $Account = "mom",
    [int] $Port = 8930,
    [switch] $Tailscale
)
$ErrorActionPreference = "Stop"

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw "Run this in an administrator PowerShell." }

$keyPattern = '(ssh-ed25519 [A-Za-z0-9+/=]+)(\s+\S.*)?$'
$newKey = $null
if ($PublicKeyFile) {
    $text = (Get-Content $PublicKeyFile -Raw).Trim()
    if ($text -notmatch "^$keyPattern") { throw "Expected an ed25519 public key (the .pub file, starting with ssh-ed25519)." }
    $newKey = $Matches[1]
}
if (-not (Get-LocalUser -Name $Account -ErrorAction Ignore)) { throw "No local account named '$Account'." }
if ($Tailscale -and -not (Get-NetAdapter -Name "Tailscale" -ErrorAction Ignore)) {
    throw "No Tailscale adapter on this PC. Install Tailscale, sign in, and run this again."
}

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
    "PermitTTY no",
    "PermitUserRC no",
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

"== Keys for $Account (tunnel only)"
$profile = (Get-CimInstance Win32_UserProfile | Where-Object { $_.LocalPath -like "*\$Account" }).LocalPath
if (-not $profile) { throw "Sign in to '$Account' once so Windows creates its profile folder, then run this again." }
$sshDir = Join-Path $profile ".ssh"
New-Item -ItemType Directory -Force $sshDir | Out-Null
$keys = Join-Path $sshDir "authorized_keys"

# Every key may open the one tunnel and nothing else. The tunnel runs with ssh -N, which never starts a command,
# so the forced command only ever answers a shell, command or file-transfer attempt, and refuses it.
$options = "restrict,port-forwarding,permitopen=`"127.0.0.1:$Port`",command=`"echo This key only opens the Z Wellness tunnel.`""
$found = @()
if (Test-Path $keys) {
    foreach ($line in Get-Content $keys) {
        if (-not $line.Trim() -or $line.TrimStart().StartsWith("#")) { continue }
        if ($line -match $keyPattern) { $found += $Matches[1] }
        else { Write-Host "Dropped a key that isn't ed25519 (only ed25519 keys are allowed): $($line.Substring(0, [Math]::Min(30, $line.Length)))..." -ForegroundColor Yellow }
    }
}
if ($newKey) { $found += $newKey }
$found = $found | Select-Object -Unique
if (-not $found) { throw "No keys to add. Pass -PublicKeyFile with a device's .pub file." }
Set-Content -Path $keys -Value ($found | ForEach-Object { "$options $_" }) -Encoding ascii
# sshd refuses keys files that other accounts can write.
icacls $keys /inheritance:r /grant "${Account}:F" /grant "SYSTEM:F" /grant "Administrators:F" | Out-Null
"$($found.Count) key(s) allowed."

"== Firewall: home network only"
Get-NetFirewallRule -Name "OpenSSH-Server-In-TCP" -ErrorAction Ignore | Disable-NetFirewallRule
Remove-NetFirewallRule -Name "Z-Wellness-SSH" -ErrorAction Ignore
New-NetFirewallRule -Name "Z-Wellness-SSH" -DisplayName "Z Wellness SSH (home network only)" -Direction Inbound `
    -Protocol TCP -LocalPort 22 -RemoteAddress LocalSubnet -Profile Private -Action Allow | Out-Null

if ($Tailscale) {
    "== Firewall: your tailnet, through the Tailscale adapter only"
    Remove-NetFirewallRule -Name "Z-Wellness-SSH-Tailscale" -ErrorAction Ignore
    # Windows often marks the Tailscale adapter Public, so the rule covers every profile but only this adapter
    # and only Tailscale's own address range.
    New-NetFirewallRule -Name "Z-Wellness-SSH-Tailscale" -DisplayName "Z Wellness SSH (Tailscale only)" -Direction Inbound `
        -Protocol TCP -LocalPort 22 -InterfaceAlias "Tailscale" -RemoteAddress "100.64.0.0/10" -Profile Any -Action Allow | Out-Null
}

"== Starting sshd"
& "$env:SystemRoot\System32\OpenSSH\sshd.exe" -t
if ($LASTEXITCODE -ne 0) { throw "sshd_config check failed. The original is at $config.before-z-wellness" }
Set-Service sshd -StartupType Automatic
Start-Service sshd

$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.PrefixOrigin -in "Dhcp", "Manual" -and $_.IPAddress -notlike "169.*" -and $_.InterfaceAlias -ne "Tailscale" } |
    Select-Object -First 1).IPAddress
""
"Done. This PC's home-network address: $ip"
if (Get-NetFirewallRule -Name "Z-Wellness-SSH-Tailscale" -ErrorAction Ignore) {
    $tsIp = (Get-NetIPAddress -InterfaceAlias "Tailscale" -AddressFamily IPv4 -ErrorAction Ignore | Select-Object -First 1).IPAddress
    "This PC's Tailscale address: $tsIp  (use this one to connect from anywhere, home included)"
}
$public = Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq "Public" -and $_.InterfaceAlias -ne "Tailscale" }
foreach ($net in $public) {
    ""
    Write-Host "This PC's '$($net.InterfaceAlias)' network is marked Public, so the firewall will block devices on it." -ForegroundColor Yellow
    Write-Host "If it's your home network, mark it Private (Settings > Network & internet > $($net.InterfaceAlias) > Network profile type)," -ForegroundColor Yellow
    Write-Host "or run:  Set-NetConnectionProfile -InterfaceAlias '$($net.InterfaceAlias)' -NetworkCategory Private" -ForegroundColor Yellow
}
