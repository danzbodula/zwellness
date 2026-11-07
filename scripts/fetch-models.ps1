# Downloads the chat shortlist into models\ and verifies each file by SHA-256.
# Safe to re-run: finished files are skipped and partial files resume.
$ErrorActionPreference = 'Stop'

$dest = Join-Path (Split-Path $PSScriptRoot -Parent) 'models'
New-Item -ItemType Directory -Force $dest | Out-Null

$files = @(
    @{ Repo = 'unsloth/Qwen3.5-4B-GGUF'; File = 'Qwen3.5-4B-Q4_K_M.gguf'; Save = 'Qwen3.5-4B-Q4_K_M.gguf'
       Sha = '00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4' }
    @{ Repo = 'unsloth/Qwen3.5-4B-GGUF'; File = 'mmproj-F16.gguf'; Save = 'Qwen3.5-4B-mmproj-F16.gguf'
       Sha = 'cd88edcf8d031894960bb0c9c5b9b7e1fea6ebee02b9f7ce925a00d12891f864' }
    @{ Repo = 'prism-ml/Ternary-Bonsai-2-9B-gguf'; File = 'Ternary-Bonsai-2-9B-Q2_0.gguf'; Save = 'Ternary-Bonsai-2-9B-Q2_0.gguf'
       Sha = '1f884aa56aacd2bbbb2e4b7abaead2b1102b74a9c75a23fc33dab916813a384d' }
    @{ Repo = 'google/gemma-4-E4B-it-qat-q4_0-gguf'; File = 'gemma-4-E4B_q4_0-it.gguf'; Save = 'gemma-4-E4B-it-qat-q4_0.gguf'
       Sha = '676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee' }
    @{ Repo = 'google/gemma-4-E4B-it-qat-q4_0-gguf'; File = 'gemma-4-E4B-it-mmproj.gguf'; Save = 'gemma-4-E4B-it-mmproj.gguf'
       Sha = '7498a37cb619e55f2fcf87eb931f56e99389ed6d432e4c5c66110694c0d65578' }
    @{ Repo = 'unsloth/Qwen3.5-9B-GGUF'; File = 'Qwen3.5-9B-Q4_K_M.gguf'; Save = 'Qwen3.5-9B-Q4_K_M.gguf'
       Sha = '03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8' }
    @{ Repo = 'google/gemma-4-12B-it-qat-q4_0-gguf'; File = 'gemma-4-12b-it-qat-q4_0.gguf'; Save = 'gemma-4-12b-it-qat-q4_0.gguf'
       Sha = '93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b' }
)

function Test-Sha($path, $sha) {
    (Get-FileHash $path -Algorithm SHA256).Hash.ToLower() -eq $sha
}

foreach ($f in $files) {
    $path = Join-Path $dest $f.Save
    if ((Test-Path $path) -and (Test-Sha $path $f.Sha)) {
        Write-Output "OK (already here): $($f.Save)"
        continue
    }
    $url = "https://huggingface.co/$($f.Repo)/resolve/main/$($f.File)"
    & curl.exe -L --fail --silent --show-error --retry 5 --retry-all-errors -C - -o $path $url
    if ($LASTEXITCODE -ne 0) { throw "Download failed for $($f.Save), curl exit $LASTEXITCODE" }
    if (-not (Test-Sha $path $f.Sha)) { throw "Checksum mismatch for $($f.Save)" }
    Write-Output "OK (downloaded): $($f.Save)"
}
Write-Output 'All files present and verified.'
