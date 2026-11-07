# Draws a fake clinical note in a script font, for pipeline testing only.
# The patient is made up. This is not real handwriting: her fake notes at M4 replace it.
param([string]$Out = 'C:\MomLLM\dev-data\fixtures\fake-note-1.png')
Add-Type -AssemblyName System.Drawing

$lines = @(
    'Client: Jane Testperson   Visit 3'
    'Sleep poor, wakes 3am. Fatigue after meals.'
    'Tongue pale, swollen, teeth marks.'
    'Takes sertraline 50 mg daily.'
    'Plan: ashwagandha 500 mg at bedtime'
    'in warm milk. Review in 2 weeks.'
)

New-Item -ItemType Directory -Force (Split-Path $Out) | Out-Null
$bmp = New-Object System.Drawing.Bitmap 1400, 900
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.TextRenderingHint = 'AntiAlias'
$g.Clear([System.Drawing.Color]::White)
$font = New-Object System.Drawing.Font 'Segoe Script', 30
$y = 50
foreach ($line in $lines) {
    $g.DrawString($line, $font, [System.Drawing.Brushes]::Black, 50, $y)
    $y += 125
}
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
Write-Output "Wrote $Out"
