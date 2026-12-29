# Wildlife and Forestry Tools for ArcGIS Pro
# Copyright (C) 2000-2026 Jeff Jenness, Jenness Enterprises, Flagstaff, Arizona
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version, together with the additional terms
# in LICENSE-ADDITIONAL-TERMS.md (preservation of the Lois Engelman
# Memorial Award notice, marking of modified versions, use of names,
# and an additional permission to link with ArcGIS Pro).
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

<#
.SYNOPSIS
One MP4 video (H.264, no sound) from a folder of pictures f000.jpg, f001.jpg, ...

.DESCRIPTION
Made for the film at the top of the help page of the Ripples tool (Jeff
Jenness, 28 December 2026: "Do you need me to compile the frames into a
video, or can you do that?"). The pictures are written by

    claude_tests\RipplesTest:  RipplesTest <folder> loop <picture> 560 rounded

and this script makes the video of them with the encoder that is part of
Windows (Windows.Media.Editing), so nothing is installed for it. It is for
Windows PowerShell 5.1 (powershell.exe), which reaches those parts of
Windows by itself; it is not for PowerShell 7.

Afterwards run mp4_faststart.py on the file: the encoder writes the video's
index at the end of the file, and a web page plays a video sooner when the
index comes first.

What was measured on the Ripples film (480 pictures of 544 by 560, 30 a
second, 28 December 2026): 2,500,000 bits a second gave a file of 5.0 MB
and 1,500,000 one of 3.0 MB, in which the fine texture of the map under the
water was visibly smoother. Each picture of the video was the picture of
that number, the first and the last among them.

.EXAMPLE
powershell -File frames_to_mp4.ps1 -Frames C:\film\rounded -Out C:\film\ripples.mp4
#>
param(
    [Parameter(Mandatory = $true)][string]$Frames,      # the folder of the pictures
    [Parameter(Mandatory = $true)][string]$Out,         # the MP4 file to write (its folder must be there)
    [int]$Rate = 30,                                    # pictures a second
    [int]$Bits = 2500000                                # bits a second
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type -AssemblyName System.Drawing
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFolder, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Editing.MediaComposition, Windows.Media.Editing, ContentType = WindowsRuntime]
$null = [Windows.Media.Editing.MediaClip, Windows.Media.Editing, ContentType = WindowsRuntime]
$null = [Windows.Media.MediaProperties.MediaEncodingProfile, Windows.Media.MediaProperties, ContentType = WindowsRuntime]
$null = [Windows.Media.Transcoding.TranscodeFailureReason, Windows.Media.Transcoding, ContentType = WindowsRuntime]

# Windows answers these calls "later"; this waits for the answer.
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
$asOp = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$asOpProgress = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperationWithProgress`2' } | Select-Object -First 1

function Wait-Op($op, [Type]$type) {
    $task = $asOp.MakeGenericMethod($type).Invoke($null, @($op))
    $task.Wait()
    $task.Result
}

$files = @(Get-ChildItem -LiteralPath $Frames -Filter 'f*.jpg' | Sort-Object Name)
if ($files.Count -eq 0) { throw "No pictures f*.jpg in $Frames" }
$first = [System.Drawing.Image]::FromFile($files[0].FullName)
$wide = $first.Width
$high = $first.Height
$first.Dispose()
if (($wide % 2) -ne 0 -or ($high % 2) -ne 0) { throw "The pictures are ${wide} by ${high}. A video needs even numbers." }

# Each picture is shown for a little under one part in $Rate of a second (in units of 100 ns), so that the
# picture that falls on the k-th moment of the video is always the k-th one. The whole is then a hair
# short of a whole number of moments, and no picture is written for the moment at its very end. (With the
# last picture made longer, to fill the last moment, the encoder wrote one picture too many: 481 for 480.)
$each = [long][Math]::Floor(10000000.0 / $Rate)
$composition = New-Object Windows.Media.Editing.MediaComposition
# PowerShell sees the list of clips as a bare COM object; its Add is reached through the interface.
$addClip = [System.Collections.Generic.ICollection[Windows.Media.Editing.MediaClip]].GetMethod('Add')
for ($k = 0; $k -lt $files.Count; $k++) {
    $file = Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync($files[$k].FullName)) ([Windows.Storage.StorageFile])
    $clip = Wait-Op ([Windows.Media.Editing.MediaClip]::CreateFromImageFileAsync($file, [TimeSpan]::FromTicks($each))) ([Windows.Media.Editing.MediaClip])
    $null = $addClip.Invoke($composition.Clips, @($clip))
}

$profile = [Windows.Media.MediaProperties.MediaEncodingProfile]::CreateMp4([Windows.Media.MediaProperties.VideoEncodingQuality]::HD720p)
$profile.Video.Width = [uint32]$wide
$profile.Video.Height = [uint32]$high
$profile.Video.FrameRate.Numerator = [uint32]$Rate
$profile.Video.FrameRate.Denominator = [uint32]1
$profile.Video.PixelAspectRatio.Numerator = [uint32]1
$profile.Video.PixelAspectRatio.Denominator = [uint32]1
$profile.Video.Bitrate = [uint32]$Bits
$profile.Audio = $null                                  # no sound track

$folder = Wait-Op ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync((Split-Path -Parent $Out))) ([Windows.Storage.StorageFolder])
$target = Wait-Op ($folder.CreateFileAsync((Split-Path -Leaf $Out), [Windows.Storage.CreationCollisionOption]::ReplaceExisting)) ([Windows.Storage.StorageFile])
$render = $composition.RenderToFileAsync($target, [Windows.Media.Editing.MediaTrimmingPreference]::Precise, $profile)
$task = $asOpProgress.MakeGenericMethod([Windows.Media.Transcoding.TranscodeFailureReason], [double]).Invoke($null, @($render))
$task.Wait()
Write-Output ("pictures " + $files.Count + ", " + $wide + " by " + $high + ", " + $Rate + " a second, " + $Bits + " bits a second")
Write-Output ("result: " + $task.Result + "; " + (Get-Item -LiteralPath $Out).Length + " bytes in " + $Out)
if ("$($task.Result)" -ne 'None') { throw "The encoder did not finish: $($task.Result)" }
