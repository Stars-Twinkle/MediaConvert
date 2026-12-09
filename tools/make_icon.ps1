# Generate icon PNGs for MediaConvert (run from project root).
Add-Type -AssemblyName System.Drawing

$out = Join-Path $PSScriptRoot '..\assets'
New-Item -ItemType Directory -Force $out | Out-Null
$out = (Resolve-Path $out).Path

$size = 256
$bmp = New-Object Drawing.Bitmap $size, $size
$g = [Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.TextRenderingHint = [Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$g.Clear([Drawing.Color]::Transparent)

$path = New-Object Drawing.Drawing2D.GraphicsPath
$r = 56
$path.AddArc(0, 0, $r, $r, 180, 90)
$path.AddArc($size - $r, 0, $r, $r, 270, 90)
$path.AddArc($size - $r, $size - $r, $r, $r, 0, 90)
$path.AddArc(0, $size - $r, $r, $r, 90, 90)
$path.CloseFigure()

$brush = New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(255, 0, 103, 192))
$g.FillPath($brush, $path)

$font = New-Object Drawing.Font ('Segoe UI', 94, [Drawing.FontStyle]::Bold, [Drawing.GraphicsUnit]::Pixel)
$fmt = New-Object Drawing.StringFormat
$fmt.Alignment = [Drawing.StringAlignment]::Center
$fmt.LineAlignment = [Drawing.StringAlignment]::Center
$white = New-Object Drawing.SolidBrush ([Drawing.Color]::White)
$rectf = New-Object Drawing.RectangleF 0, 0, $size, $size
$g.DrawString('MC', $font, $white, $rectf, $fmt)

$bmp.Save((Join-Path $out 'icon-256.png'), [Drawing.Imaging.ImageFormat]::Png)
foreach ($s in 16, 24, 32, 48, 64, 128) {
    $t = New-Object Drawing.Bitmap $s, $s
    $tg = [Drawing.Graphics]::FromImage($t)
    $tg.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::HighQuality
    $tg.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $tg.DrawImage($bmp, 0, 0, $s, $s)
    $t.Save((Join-Path $out "icon-$s.png"), [Drawing.Imaging.ImageFormat]::Png)
    $tg.Dispose(); $t.Dispose()
}
$g.Dispose(); $bmp.Dispose(); $brush.Dispose(); $white.Dispose(); $font.Dispose()
Write-Host "icons written to $out"
