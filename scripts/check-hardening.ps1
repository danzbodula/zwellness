# Checks the parts of the M8 security checklist that a script can check. Read-only.
# Run it yourself, from your normal account and again from her account. Claude Code doesn't run it,
# because it looks inside C:\MomLLM-Data.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check-hardening.ps1
$results = New-Object System.Collections.Generic.List[object]
function Check($name, $state, $detail) { $results.Add([pscustomobject]@{ Check = $name; Result = $state; Detail = $detail }) }

# 1. Services listen only on 127.0.0.1.
$ports = 8930, 8931, 8932
$listeners = Get-NetTCPConnection -State Listen -ErrorAction Ignore | Where-Object { $ports -contains $_.LocalPort }
if (-not $listeners) { Check 'Local-only listeners' 'MANUAL' 'Start the backend and run this again.' }
elseif ($listeners | Where-Object { $_.LocalAddress -ne '127.0.0.1' }) { Check 'Local-only listeners' 'FAIL' 'Something listens beyond 127.0.0.1.' }
else { Check 'Local-only listeners' 'PASS' 'Every listener is on 127.0.0.1.' }

# 2. Nothing lives in OneDrive.
$oneDrive = $env:OneDrive
foreach ($folder in 'C:\MomLLM', 'C:\MomLLM-Data') {
    if ($oneDrive -and $folder.StartsWith($oneDrive, 'OrdinalIgnoreCase')) { Check "Not in OneDrive: $folder" 'FAIL' 'Move it out.' }
    else { Check "Not in OneDrive: $folder" 'PASS' '' }
}
if (Get-Process OneDrive -ErrorAction Ignore) { Check 'OneDrive on this account' 'WARN' 'OneDrive is running. Make sure it never syncs C:\MomLLM-Data.' }
else { Check 'OneDrive on this account' 'PASS' 'Not running.' }

# 3. Which account is this?
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
$inAdmins = [bool](& whoami /groups | Select-String 'S-1-5-32-544')
$me = $env:USERNAME
if ($inAdmins) { Check "Account type: $me" 'WARN' 'This account is an administrator. Claude Code should run from a standard account.' }
else { Check "Account type: $me" 'PASS' 'Standard account.' }

# 4. Patient folders: denied to the developer account, open to hers.
$locked = 'inbox', 'patient-notes', 'backups', 'logs'
foreach ($name in $locked) {
    $path = "C:\MomLLM-Data\$name"
    try { $null = Get-ChildItem $path -ErrorAction Stop; $readable = $true } catch { $readable = $false }
    if ($me -eq 'mom') { Check "Her access: $name" ($(if ($readable) { 'PASS' } else { 'FAIL' })) '' }
    else { Check "Locked from ${me}: $name" ($(if ($readable) { 'FAIL' } else { 'PASS' })) '' }
}

# 5. Real data is still switched off until this checklist passes.
$app = Get-Content C:\MomLLM\config\app.toml -Raw
$prod = [regex]::Match($app, '\[environments\.prod\][\s\S]*?hardening_passed\s*=\s*(\w+)').Groups[1].Value
Check 'Real data switch' 'INFO' "hardening_passed = $prod for production."

# 6. The model server is blocked from the internet.
$rule = Get-NetFirewallApplicationFilter -ErrorAction Ignore | Where-Object { $_.Program -like '*llama-server.exe' } |
    Get-NetFirewallRule -ErrorAction Ignore | Where-Object { $_.Direction -eq 'Outbound' -and $_.Action -eq 'Block' -and $_.Enabled -eq 'True' }
if ($rule) { Check 'Model server firewall block' 'PASS' $rule[0].DisplayName }
else { Check 'Model server firewall block' 'FAIL' 'See ROADMAP.md, M8, for the command to add it as administrator.' }

# 7. No git remote, so nothing can be pushed.
$remotes = & git -C C:\MomLLM remote 2>$null
if ($remotes) { Check 'No git remote' 'FAIL' "Remote found: $remotes" } else { Check 'No git remote' 'PASS' '' }

# 8. Disk encryption needs administrator rights to read.
Check 'Disk encryption' 'MANUAL' 'Settings, Privacy & security, Device encryption. Must be on.'
Check 'Windows Backup and cloud sync' 'MANUAL' 'Off on her account.'
Check 'Network unplugged test' 'MANUAL' 'Unplug, then ask a question. It must answer from the shelves.'

$results | Format-Table -AutoSize -Wrap
$failed = @($results | Where-Object Result -eq 'FAIL').Count
Write-Output "$failed check(s) failed. MANUAL items need a person."
