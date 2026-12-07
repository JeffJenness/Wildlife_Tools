# Generates the button icons of Weather Station Data and of Summarize ERA5 Data for Features from
# weather_station_icon.svg, era5_summary_icon.svg and their _dark.svg versions:
#   Images\WeatherStationData_16.png / _32.png, Images\SummarizeERA5Data_16.png / _32.png       light theme
#   DarkImages\... (same names -- ArcGIS Pro picks DarkImages automatically)                    dark theme
# Rerun after editing an SVG, then rebuild the add-in.

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

$inkscape = "C:\Program Files\Inkscape\bin\inkscape.com"
$root = Split-Path $PSScriptRoot -Parent
$lightDir = Join-Path $root "WildlifeTools\Images"
$darkDir = Join-Path $root "WildlifeTools\DarkImages"
$tmpDir = Join-Path $env:TEMP "station_era5_summary_icons"
New-Item -ItemType Directory -Force $tmpDir | Out-Null

function Export-Icon($svgPath, $outPath, [int]$size) {
    $tmp = Join-Path $tmpDir "raw.png"
    if (Test-Path $tmp) { Remove-Item $tmp -Force }
    & $inkscape $svgPath --export-type=png --export-filename="$tmp" --export-height=$size | Out-Null
    if (-not (Test-Path $tmp)) { throw "Inkscape export failed for $svgPath" }

    $src = [System.Drawing.Bitmap]::FromFile($tmp)
    try {
        $dst = New-Object System.Drawing.Bitmap($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
        $dst.SetResolution(96, 96)
        $g = [System.Drawing.Graphics]::FromImage($dst)
        $destRect = New-Object System.Drawing.Rectangle(
            [int][Math]::Floor(($size - $src.Width) / 2),
            [int][Math]::Floor(($size - $src.Height) / 2),
            $src.Width, $src.Height)
        $g.DrawImage($src, $destRect, 0, 0, $src.Width, $src.Height, [System.Drawing.GraphicsUnit]::Pixel)
        $g.Dispose()
        $dst.Save($outPath, [System.Drawing.Imaging.ImageFormat]::Png)
        $dst.Dispose()
    } finally {
        $src.Dispose()
    }
}

$icons = @(
    @{ Svg = "weather_station_icon"; Png = "WeatherStationData" },
    @{ Svg = "era5_summary_icon"; Png = "SummarizeERA5Data" }
)
foreach ($icon in $icons) {
    $lightSvg = Join-Path $PSScriptRoot ($icon.Svg + ".svg")
    $darkSvg = Join-Path $PSScriptRoot ($icon.Svg + "_dark.svg")
    foreach ($size in 16, 32) {
        Export-Icon $lightSvg (Join-Path $lightDir ("{0}_{1}.png" -f $icon.Png, $size)) $size
        Export-Icon $darkSvg (Join-Path $darkDir ("{0}_{1}.png" -f $icon.Png, $size)) $size
        Write-Host ("  {0}_{1}.png (light + dark)" -f $icon.Png, $size)
    }
}
Write-Host "Done."
