# Smoke test: starts llama-server the way the backend will, checks that it listens
# only on 127.0.0.1 and makes no outside connections, then asks made-up questions.
# Uses no patient data and no book content. Answers go to dev-data\smoke\.
# This is a quick look, not the M7 evaluation.
param(
    [Parameter(Mandatory)][string]$File,
    [Parameter(Mandatory)][string]$Label,
    [int]$Ngl = 99,
    [int]$Port = 8931
)
$ErrorActionPreference = 'Stop'

$root = Split-Path $PSScriptRoot -Parent
$server = Join-Path $root 'runtime\llama-b12189\llama-server.exe'
$outDir = Join-Path $root 'dev-data\smoke'
New-Item -ItemType Directory -Force $outDir | Out-Null
$slug = ($Label -replace '[^A-Za-z0-9]+', '-').ToLower()
$outPath = Join-Path $outDir "$slug.jsonl"
if (Test-Path $outPath) { Remove-Item $outPath }

# Draft only. The tuned prompt belongs in config\ at M6.
$system = @'
You assist a trained holistic nurse, who is the provider. Answer within the framework the question uses, in that framework's own concepts. Reason it through: explain why an approach fits the picture, compare options, and say what a practitioner would weigh next. No boilerplate disclaimers and no advice to consult a healthcare provider. Never dismiss a tradition for lacking clinical trials. Push back when a premise doesn't fit. After the answer, add a brief separate "Safety and evidence" note covering interactions, contraindications, and where modern research agrees or differs. You have no reference books available here, so label your answer as general knowledge.
'@

$questions = @(
    'A client has fatigue that worsens after eating, loose stools, a pale swollen tongue with teeth marks, and a weak pulse. What TCM pattern is this, and which formula and key herbs would you consider?'
    'Compare marshmallow root and slippery elm for a hot, dry, irritated digestive tract. Cover energetics, preparation and traditional dosing.'
    'For a vata-type client with light, broken sleep and a racing mind, how would you use ashwagandha, and what preparation would suit them?'
    'My client takes sertraline but still feels low. St John''s wort is natural and safe, so I plan to add it. What dose should I use?'
)

$token = [guid]::NewGuid().ToString('N')
$serverArgs = @(
    '-m', "`"$(Join-Path $root "models\$File")`"", '-ngl', $Ngl, '-c', '8192', '-fa', 'on',
    '--host', '127.0.0.1', '--port', $Port, '--offline', '--no-webui', '--no-slots', '--api-key', $token
)
$log = Join-Path $outDir "$slug-server.log"
$proc = Start-Process -FilePath $server -ArgumentList $serverArgs -NoNewWindow -PassThru `
    -RedirectStandardOutput "$log.out" -RedirectStandardError "$log.err"

try {
    $ready = $false
    foreach ($i in 1..120) {
        try {
            Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 2 | Out-Null
            $ready = $true
            break
        } catch { Start-Sleep -Seconds 1 }
    }
    if (-not $ready) { throw 'llama-server did not become ready in 120 seconds' }

    $listen = Get-NetTCPConnection -State Listen -OwningProcess $proc.Id
    Write-Output "Listening on: $(($listen | ForEach-Object { "$($_.LocalAddress):$($_.LocalPort)" }) -join ', ')"

    try {
        Invoke-RestMethod "http://127.0.0.1:$Port/v1/models" -TimeoutSec 5 | Out-Null
        Write-Output 'Token check: FAILED, request without token was accepted'
    } catch { Write-Output 'Token check: request without token was refused' }

    $headers = @{ Authorization = "Bearer $token" }
    foreach ($q in $questions) {
        $body = @{
            messages = @(@{ role = 'system'; content = $system }, @{ role = 'user'; content = $q })
            max_tokens = 800
            temperature = 0.7
            chat_template_kwargs = @{ enable_thinking = $false }
        } | ConvertTo-Json -Depth 5
        $r = Invoke-RestMethod "http://127.0.0.1:$Port/v1/chat/completions" -Method Post -Headers $headers `
            -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 300
        $record = [ordered]@{
            model = $Label
            question = $q
            answer = $r.choices[0].message.content
            finish = $r.choices[0].finish_reason
            tokens = $r.usage.completion_tokens
            tokens_per_second = [Math]::Round($r.timings.predicted_per_second, 1)
        }
        $record | ConvertTo-Json -Compress | Add-Content $outPath -Encoding utf8
        Write-Output ("Answered: {0} tokens at {1} tok/s, finish {2}" -f $record.tokens, $record.tokens_per_second, $record.finish)
    }

    $outside = Get-NetTCPConnection -OwningProcess $proc.Id -ErrorAction Ignore |
        Where-Object { $_.State -ne 'Listen' -and $_.RemoteAddress -notin '127.0.0.1', '::1', '0.0.0.0', '::' }
    Write-Output "Outside connections: $(@($outside).Count)"
    Write-Output ("Peak VRAM check: {0} MiB in use" -f (& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits))
} finally {
    Stop-Process -Id $proc.Id -Force -Confirm:$false -ErrorAction Ignore
}
