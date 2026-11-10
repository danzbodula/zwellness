<#
Opens Z Wellness on a Windows laptop. Double-click "Open Z Wellness.cmd" next to this file, or run this in PowerShell.

The AI runs on the Windows PC at home. This opens an encrypted SSH tunnel to it, over Tailscale or the home
network, then opens the app in your browser at http://127.0.0.1:8930. The PC only allows this one tunnel.

First time only:
  1. ssh-keygen -t ed25519 -f "$env:USERPROFILE\.ssh\z-wellness"      (set a passphrase: it asks for it each time)
  2. Copy z-wellness.pub to the PC and run scripts\setup-ssh-server.ps1 -PublicKeyFile <it> -Tailscale there.
  3. Put the PC's Tailscale address in your profile folder:
       Set-Content "$env:USERPROFILE\.z-wellness-pc" 100.x.y.z
#>
$ErrorActionPreference = "Stop"

$Port = 8930
$Key = Join-Path $env:USERPROFILE ".ssh\z-wellness"
$Account = "mom"
$AddressFile = Join-Path $env:USERPROFILE ".z-wellness-pc"
$Ssh = Join-Path $env:SystemRoot "System32\OpenSSH\ssh.exe"

function Stop-WithMessage([string] $Message) {
    Write-Host $Message -ForegroundColor Yellow
    Read-Host "Press Enter to close" | Out-Null
    exit 1
}

if (-not (Test-Path $Ssh)) {
    Stop-WithMessage "Windows' SSH client isn't installed. Settings > System > Optional features > Add a feature > OpenSSH Client."
}
if (-not (Test-Path $AddressFile)) {
    Stop-WithMessage "Put the PC's Tailscale address in $AddressFile first, for example:  Set-Content `"$AddressFile`" 100.101.102.103"
}
$Pc = (Get-Content $AddressFile -Raw).Trim()
if (-not (Test-Path $Key)) {
    Stop-WithMessage "No key at $Key. Run:  ssh-keygen -t ed25519 -f `"$Key`""
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Ignore) {
    Stop-WithMessage "Something on this laptop is already using port $Port. If it's an old tunnel, close that window."
}

function Test-Port {
    $client = New-Object System.Net.Sockets.TcpClient
    try { $client.ConnectAsync("127.0.0.1", $Port).Wait(300) -and $client.Connected } catch { $false } finally { $client.Dispose() }
}

Write-Host "Connecting to Z Wellness on $Pc ..."
# The tunnel shares this window, so ssh can ask for the key's passphrase here. accept-new: trust the PC's key the
# first time, and refuse if it ever changes. ConnectTimeout: say so quickly when the PC is off or Tailscale is down.
$sshArgs = @(
    "-N", "-i", "`"$Key`"", "-o", "IdentitiesOnly=yes", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=30",
    "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=8",
    "-L", "127.0.0.1:${Port}:127.0.0.1:${Port}", "$Account@$Pc"
)
$tunnel = Start-Process -FilePath $Ssh -ArgumentList $sshArgs -NoNewWindow -PassThru

try {
    # Up to two minutes, to leave time to type the passphrase.
    $deadline = (Get-Date).AddMinutes(2)
    while ((Get-Date) -lt $deadline) {
        if (Test-Port) {
            Start-Process "http://127.0.0.1:$Port/"
            Write-Host ""
            Write-Host "Z Wellness is open in your browser. Keep this window open while you use it; close it to disconnect."
            $tunnel.WaitForExit()
            exit 0
        }
        if ($tunnel.HasExited) {
            Stop-WithMessage "Couldn't connect. Is the PC on, is Tailscale connected on both, and is Z Wellness running on the PC?"
        }
        Start-Sleep -Milliseconds 500
    }
    Stop-WithMessage "The tunnel opened but Z Wellness didn't answer. Is the backend running on the PC?"
}
finally {
    if (-not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -ErrorAction Ignore }
}
