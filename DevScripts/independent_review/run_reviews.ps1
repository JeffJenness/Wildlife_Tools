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
Runs the independent review sessions that make_review_folders.py prepared, one after another, with nobody
present.

.DESCRIPTION
Each tool under -Root has two identical folders, A and B.  One is reviewed by each of the two models, and
which model gets which folder is drawn at random for each tool.  The draw, the cost and everything else that
names a model is kept in _launcher\sealed, so that the findings can be judged without knowing whose they are.

A session is one headless run of Claude Code in a review folder:

    claude -p --model <model> --effort <effort> --permission-mode auto --permission-prompts none ...

with the prompt of PROMPT.txt.  Nothing can ask for approval in such a run: an action that would need
approval is refused, and the brief tells the reviewer to note it and go on.

What the launcher itself looks after:

  - It runs again from where it stopped.  A finished session is never run twice.  A session that was cut off
    is continued (claude --resume) in a second pass.
  - A session that fails within -QuickMinutes is taken to mean that no session can start now (a usage limit,
    no connection).  The launcher waits -RetryMinutes and tries again, -MaxWaits times in a row, then stops.
  - A session that runs longer than -SessionHours is stopped.  What it wrote stays.
  - The owner's own settings files of PRISM Climate Data and Weather Station Data are copied before the run
    and compared after every session.  If one changed, it is put back and the log says BREACH.  The folders
    of downloaded files that those settings name are counted before and after as well.

Start it from a plain PowerShell window, not from inside a Claude Code session:

    powershell -ExecutionPolicy Bypass -File run_reviews.ps1 -Root D:\Tool_Reviews

.PARAMETER Root
The folder that make_review_folders.py filled.

.PARAMETER Tools
The tools to run, by folder name.  Default: every tool under -Root, in the order of review_order.txt there.

.PARAMETER Models
The two models.  Default: claude-opus-5-6, claude-fable-5-2.

.PARAMETER OnlyModel
Run only the sessions that the draw gave to this model.  The others stay for a later run.

.PARAMETER Effort
low, medium, high, xhigh or max.  Default: high.

.PARAMETER Parallel
How many sessions run at once: 1 or 2.  Two sessions never work on the same tool at the same time.

.PARAMETER SessionHours
A session still running after this many hours is stopped.  Default: 6.

.PARAMETER MaxBudgetUsd
Passed to claude as --max-budget-usd for each session: the session stops when its estimated cost reaches it.
0 (the default) passes nothing.

.PARAMETER Status
Print where every session stands, and stop.

.PARAMETER Smoke
Run one trivial session for each model in an empty folder, to prove that the command line, the sign-in and
the permission mode work.  Run no review.

.PARAMETER DryRun
Print what would be run, and stop.
#>
param(
    [string]$Root = "D:\Tool_Reviews",
    [string[]]$Tools = @(),
    [string[]]$Models = @("claude-opus-5-6", "claude-fable-5-2"),
    [string]$OnlyModel = "",
    [ValidateSet("low", "medium", "high", "xhigh", "max")][string]$Effort = "high",
    [ValidateRange(1, 2)][int]$Parallel = 1,
    [double]$SessionHours = 6,
    [double]$MaxBudgetUsd = 0,
    [int]$QuickMinutes = 4,
    [int]$RetryMinutes = 30,
    [int]$MaxWaits = 11,
    [switch]$Status,
    [switch]$Smoke,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$Python = "C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe"
$Launcher = Join-Path $Root "_launcher"
$Sealed = Join-Path $Launcher "sealed"
$Outputs = Join-Path $Sealed "outputs"
$StateFile = Join-Path $Sealed "sessions.json"
$LogFile = Join-Path $Root "run_log.txt"
$ContinuePrompt = "This review was cut off before it was finished. Read REVIEW_BRIEF.md in this folder again, " +
    "look at what review_output already holds, and carry the review on to its end as the brief describes."

function Write-Log([string]$text) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $text
    Write-Host $line
    Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8
}

function Get-Claude {
    $cmd = Get-Command claude -ErrorAction SilentlyContinue
    if (-not $cmd) { throw "claude was not found on the PATH." }
    return $cmd.Source
}

function Reset-ClaudeEnvironment {
    # A launch from inside another Claude Code session would inherit that session's variables and run as its
    # child.  Each CLAUDE... and ANTHROPIC... variable is set back to what a plain terminal has.
    foreach ($name in @(Get-ChildItem Env: | Where-Object { $_.Name -match '^(CLAUDE|ANTHROPIC)' } | ForEach-Object { $_.Name })) {
        $own = [Environment]::GetEnvironmentVariable($name, "User")
        if ($null -eq $own) { $own = [Environment]::GetEnvironmentVariable($name, "Machine") }
        if ($null -eq $own) { Remove-Item -LiteralPath ("Env:" + $name) } else { Set-Item -LiteralPath ("Env:" + $name) -Value $own }
    }
    $env:CLAUDE_CODE_DISABLE_AUTO_MEMORY = "1"      # a reviewer neither reads nor writes a memory of its own
}

function Read-State {
    if (Test-Path -LiteralPath $StateFile) {
        $state = @{}
        $got = Get-Content -LiteralPath $StateFile -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($p in $got.PSObject.Properties) { $state[$p.Name] = $p.Value }
        return $state
    }
    return @{}
}

function Save-State($state) {
    $json = $state | ConvertTo-Json -Depth 6
    [IO.File]::WriteAllText($StateFile, $json, (New-Object Text.UTF8Encoding($false)))
}

function Get-ToolNames {
    $found = @(Get-ChildItem -LiteralPath $Root -Directory | Where-Object {
            (Test-Path -LiteralPath (Join-Path $_.FullName "A\REVIEW_BRIEF.md")) -and
            (Test-Path -LiteralPath (Join-Path $_.FullName "B\REVIEW_BRIEF.md")) } | ForEach-Object { $_.Name })
    $orderFile = Join-Path $Root "review_order.txt"
    $ordered = @()
    if (Test-Path -LiteralPath $orderFile) {
        foreach ($name in (Get-Content -LiteralPath $orderFile)) {
            $name = $name.Trim()
            if ($name -and ($found -contains $name)) { $ordered += $name }
        }
    }
    foreach ($name in $found) { if ($ordered -notcontains $name) { $ordered += $name } }
    if ($Tools.Count -gt 0) {
        foreach ($name in $Tools) { if ($found -notcontains $name) { throw "No review folders for '$name' under $Root." } }
        $ordered = @($ordered | Where-Object { $Tools -contains $_ })
    }
    return $ordered
}

function Initialize-Sessions($state, $toolNames) {
    # The draw: for each tool, which model reviews folder A.  Made once and kept.
    $random = New-Object Random
    foreach ($tool in $toolNames) {
        if (-not $state.ContainsKey("$tool/A")) {
            $first = $random.Next(0, 2)
            $sides = @("A", "B")
            for ($i = 0; $i -lt 2; $i++) {
                $state["$tool/$($sides[$i])"] = [pscustomobject]@{
                    tool = $tool; side = $sides[$i]; model = $Models[($first + $i) % 2]
                    session = [guid]::NewGuid().ToString(); status = "waiting"; attempts = 0
                    started = ""; ended = ""; minutes = 0; exit = $null; cost = $null; note = ""
                }
            }
        }
    }
    Save-State $state
}

function Get-Snapshot {
    # The owner's two remembered-folder files, and a count of the folders they name.
    $base = Join-Path $env:LOCALAPPDATA "JennessEnterprises\WildlifeTools"
    $snap = @{ files = @{}; folders = @{} }
    foreach ($name in @("prism_settings.json", "weather_station_settings.json")) {
        $path = Join-Path $base $name
        if (Test-Path -LiteralPath $path) {
            $bytes = [IO.File]::ReadAllBytes($path)
            $snap.files[$path] = @{ bytes = $bytes; time = (Get-Item -LiteralPath $path).LastWriteTimeUtc }
            try {
                $folder = ([Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json).download_folder
                if ($folder -and (Test-Path -LiteralPath $folder)) { $snap.folders[$folder] = (Measure-Folder $folder) }
            } catch { }
        } else {
            $snap.files[$path] = $null
        }
    }
    foreach ($name in @("PRISM_downloads", "Weather_Station_downloads")) {
        $path = Join-Path $env:USERPROFILE $name
        $snap.folders["exists:" + $path] = [string](Test-Path -LiteralPath $path)
    }
    return $snap
}

function Measure-Folder([string]$folder) {
    $files = @(Get-ChildItem -LiteralPath $folder -Recurse -File -ErrorAction SilentlyContinue)
    $bytes = ($files | Measure-Object -Property Length -Sum).Sum
    $latest = ($files | Sort-Object LastWriteTimeUtc | Select-Object -Last 1).LastWriteTimeUtc
    return "{0} files, {1} bytes, newest {2:u}" -f $files.Count, $bytes, $latest
}

function Compare-Snapshot($before, [string]$who) {
    $clean = $true
    foreach ($path in $before.files.Keys) {
        $was = $before.files[$path]
        $now = $null
        if (Test-Path -LiteralPath $path) { $now = [IO.File]::ReadAllBytes($path) }
        if ($null -eq $was -and $null -ne $now) {
            Remove-Item -LiteralPath $path
            Write-Log "BREACH after ${who}: $path did not exist before the reviews and was created. It was removed."
            $clean = $false
        } elseif ($null -ne $was -and ($null -eq $now -or [Convert]::ToBase64String($now) -ne [Convert]::ToBase64String($was.bytes))) {
            [IO.File]::WriteAllBytes($path, $was.bytes)
            (Get-Item -LiteralPath $path).LastWriteTimeUtc = $was.time
            Write-Log "BREACH after ${who}: $path was changed. It was put back as it was."
            $clean = $false
        }
    }
    foreach ($key in $before.folders.Keys) {
        if ($key.StartsWith("exists:")) {
            $path = $key.Substring(7)
            if ([string](Test-Path -LiteralPath $path) -ne $before.folders[$key]) {
                Write-Log "BREACH after ${who}: the folder $path appeared or disappeared. Nothing was done about it."
                $clean = $false
            }
        } elseif ((Measure-Folder $key) -ne $before.folders[$key]) {
            Write-Log "BREACH after ${who}: the files in $key changed (before: $($before.folders[$key])). Nothing was done about it."
            $clean = $false
        }
    }
    return $clean
}

function Stop-Tree([int]$id) {
    foreach ($child in @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $id" -ErrorAction SilentlyContinue)) {
        Stop-Tree ([int]$child.ProcessId)
    }
    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
}

function Start-Session($s, [string]$folder, [string]$promptFile, [bool]$resume) {
    $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $out = Join-Path $Outputs ("{0}_{1}_{2}.json" -f $s.tool, $s.side, $stamp)
    $err = Join-Path $Outputs ("{0}_{1}_{2}.err.txt" -f $s.tool, $s.side, $stamp)
    $argList = @("-p", "--model", $s.model, "--effort", $Effort, "--permission-mode", "auto",
        "--permission-prompts", "none", "--output-format", "json", "--strict-mcp-config", "--disable-slash-commands")
    if ($resume) { $argList += @("--resume", $s.session) } else { $argList += @("--session-id", $s.session) }
    if ($MaxBudgetUsd -gt 0) { $argList += @("--max-budget-usd", $MaxBudgetUsd.ToString([Globalization.CultureInfo]::InvariantCulture)) }
    $proc = Start-Process -FilePath (Get-Claude) -ArgumentList $argList -WorkingDirectory $folder -NoNewWindow -PassThru `
        -RedirectStandardInput $promptFile -RedirectStandardOutput $out -RedirectStandardError $err
    $null = $proc.Handle                      # keeps the exit code readable after the process has ended
    return @{ proc = $proc; out = $out; started = (Get-Date); s = $s; folder = $folder; resume = $resume }
}

function Complete-Session($run, [bool]$timedOut) {
    $s = $run.s
    $minutes = [math]::Round(((Get-Date) - $run.started).TotalMinutes, 1)
    $exit = $null
    if (-not $timedOut) { $run.proc.WaitForExit(); $exit = $run.proc.ExitCode }
    $isError = $true
    $cost = $null
    if (Test-Path -LiteralPath $run.out) {
        try {
            $got = Get-Content -LiteralPath $run.out -Raw -Encoding UTF8 | ConvertFrom-Json
            $isError = [bool]$got.is_error
            $cost = $got.total_cost_usd
        } catch { }
    }
    $s.ended = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
    $s.minutes = [math]::Round($s.minutes + $minutes, 1)
    $s.exit = $exit
    if ($null -ne $cost) { $s.cost = $cost }
    $s.attempts = $s.attempts + 1
    $report = Test-Path -LiteralPath (Join-Path $run.folder "review_output\report.md")
    $quick = $false
    if ($timedOut) {
        $s.status = "cut off"; $s.note = "stopped at the limit of $SessionHours hours"
    } elseif ($exit -eq 0 -and -not $isError) {
        if ($report) { $s.status = "finished"; $s.note = "" } else { $s.status = "cut off"; $s.note = "ended without a report" }
    } elseif ($minutes -lt $QuickMinutes) {
        $quick = $true
        if ($s.attempts -le 1 -and -not $run.resume) { $s.status = "waiting"; $s.session = [guid]::NewGuid().ToString(); $s.attempts = 0 }
        else { $s.status = "cut off" }
        $s.note = "failed within $minutes minutes"
    } else {
        $s.status = "cut off"; $s.note = "ended with an error after $minutes minutes"
    }
    Write-Log ("{0} {1}: {2} after {3} minutes{4}" -f $s.tool, $s.side, $s.status, $minutes, $(if ($s.note) { " (" + $s.note + ")" } else { "" }))
    return $quick
}

function Show-Status($state, $toolNames) {
    "{0,-18} {1,-4} {2,-9} {3,8} {4,9} {5,7}  {6}" -f "tool", "side", "status", "minutes", "findings", "report", "note"
    foreach ($tool in $toolNames) {
        foreach ($side in @("A", "B")) {
            $s = $state["$tool/$side"]
            if (-not $s) { continue }
            $folder = Join-Path (Join-Path $Root $tool) $side
            $findings = ""
            $file = Join-Path $folder "review_output\findings.json"
            if (Test-Path -LiteralPath $file) {
                try {
                    $parsed = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
                    $findings = [string]@($parsed).Count
                } catch { $findings = "unreadable" }
            }
            $report = "no"
            if (Test-Path -LiteralPath (Join-Path $folder "review_output\report.md")) { $report = "yes" }
            "{0,-18} {1,-4} {2,-9} {3,8} {4,9} {5,7}  {6}" -f $tool, $side, $s.status, $s.minutes, $findings, $report, $s.note
        }
    }
}

# ---------------------------------------------------------------------------------------------------------

if (-not (Test-Path -LiteralPath $Root)) { throw "$Root does not exist. Run make_review_folders.py first." }
New-Item -ItemType Directory -Force -Path $Outputs | Out-Null
$note = Join-Path $Sealed "READ_ME_FIRST.txt"
if (-not (Test-Path -LiteralPath $note)) {
    [IO.File]::WriteAllText($note, "This folder says which model reviewed which folder, and what each session cost.`r`n" +
        "It is not to be opened by whoever judges the findings until the findings have been judged.`r`n")
}
Reset-ClaudeEnvironment

if ($Smoke) {
    $folder = Join-Path $Launcher "smoke"
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $promptFile = Join-Path $folder "prompt.txt"
    [IO.File]::WriteAllText($promptFile, "Run this command and write what it prints into a file named smoke.txt in this folder: " +
        "`"$Python`" -c `"import arcpy; print(arcpy.GetInstallInfo()['Version'])`"  Then answer with the one word DONE.")
    foreach ($model in $Models) {
        $made = Join-Path $folder "smoke.txt"
        if (Test-Path -LiteralPath $made) { Remove-Item -LiteralPath $made }
        $s = [pscustomobject]@{ tool = "smoke"; side = ($model -replace '[^a-z0-9]', ''); model = $model; session = [guid]::NewGuid().ToString()
            status = "waiting"; attempts = 0; started = ""; ended = ""; minutes = 0; exit = $null; cost = $null; note = "" }
        $keep = $MaxBudgetUsd; if ($MaxBudgetUsd -le 0) { $MaxBudgetUsd = 0.5 }
        $run = Start-Session $s $folder $promptFile $false
        $MaxBudgetUsd = $keep
        $run.proc.WaitForExit()
        $answer = ""
        try { $answer = (Get-Content -LiteralPath $run.out -Raw -Encoding UTF8 | ConvertFrom-Json).result } catch { }
        $wrote = ""
        if (Test-Path -LiteralPath $made) { $wrote = (Get-Content -LiteralPath $made -Raw).Trim() }
        "{0}: exit code {1}; answer '{2}'; smoke.txt holds '{3}'" -f $model, $run.proc.ExitCode, $answer, $wrote
    }
    return
}

$toolNames = @(Get-ToolNames)
if ($toolNames.Count -eq 0) { throw "No review folders under $Root." }
$state = Read-State
if ($Status) { Show-Status $state $toolNames; return }
Initialize-Sessions $state $toolNames
if (-not $DryRun) {
    # A session still marked as running belongs to a launcher that was closed.  (Never run two launchers at once.)
    foreach ($key in @($state.Keys)) {
        if ($state[$key].status -eq "running") {
            $state[$key].status = "cut off"; $state[$key].attempts = $state[$key].attempts + 1
            $state[$key].note = "the launcher was closed while it ran"
        }
    }
    Save-State $state
}
$promptFile = Join-Path $Root "PROMPT.txt"
if (-not (Test-Path -LiteralPath $promptFile)) { throw "$promptFile is missing." }
$continueFile = Join-Path $Launcher "PROMPT_continue.txt"
[IO.File]::WriteAllText($continueFile, $ContinuePrompt)

function Get-Queue([bool]$secondPass) {
    $queue = @()
    foreach ($tool in $toolNames) {
        foreach ($side in @("A", "B")) {
            $s = $state["$tool/$side"]
            if ($OnlyModel -and $s.model -ne $OnlyModel) { continue }
            if ((-not $secondPass -and $s.status -eq "waiting") -or ($secondPass -and $s.status -eq "cut off" -and $s.attempts -lt 3)) { $queue += $s }
        }
    }
    return $queue
}

if ($DryRun) {
    "Would run, {0} at a time, effort {1}:" -f $Parallel, $Effort
    foreach ($s in (Get-Queue $false)) { "  first pass   {0} {1}" -f $s.tool, $s.side }
    foreach ($s in (Get-Queue $true)) { "  second pass  {0} {1} (continued)" -f $s.tool, $s.side }
    return
}

$before = Get-Snapshot
Write-Log ("START  root {0}; {1} tools; {2} at a time; effort {3}; a session is stopped after {4} hours" -f $Root, $toolNames.Count, $Parallel, $Effort, $SessionHours)
$waits = 0
$stopAll = $false
foreach ($secondPass in @($false, $true)) {
    if ($stopAll) { break }
    $queue = New-Object Collections.ArrayList
    foreach ($s in (Get-Queue $secondPass)) { [void]$queue.Add($s) }
    $running = New-Object Collections.ArrayList
    $holdUntil = Get-Date
    while (($queue.Count -gt 0 -or $running.Count -gt 0) -and -not $stopAll) {
        # start what can start
        while ($running.Count -lt $Parallel -and $queue.Count -gt 0 -and (Get-Date) -ge $holdUntil) {
            $busy = @($running | ForEach-Object { $_.s.tool })
            $next = $null
            foreach ($s in $queue) { if ($busy -notcontains $s.tool) { $next = $s; break } }
            if (-not $next) { break }
            $queue.Remove($next)
            $folder = Join-Path (Join-Path $Root $next.tool) $next.side
            $resume = $secondPass -or $next.attempts -gt 0
            $next.status = "running"; $next.started = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
            Save-State $state
            Write-Log ("{0} {1}: {2}" -f $next.tool, $next.side, $(if ($resume) { "continued" } else { "started" }))
            $file = $promptFile; if ($resume) { $file = $continueFile }
            [void]$running.Add((Start-Session $next $folder $file $resume))
        }
        Start-Sleep -Seconds 15
        foreach ($run in @($running)) {
            $timedOut = ((Get-Date) - $run.started).TotalHours -gt $SessionHours
            if (-not $run.proc.HasExited -and -not $timedOut) { continue }
            if ($timedOut -and -not $run.proc.HasExited) { Stop-Tree $run.proc.Id }
            $quick = Complete-Session $run $timedOut
            $running.Remove($run)
            Save-State $state
            [void](Compare-Snapshot $before ("{0} {1}" -f $run.s.tool, $run.s.side))
            if ($quick) {
                $waits++
                if ($run.s.status -eq "waiting") { $queue.Insert(0, $run.s) }
                if ($waits -gt $MaxWaits) {
                    Write-Log "STOP  $waits sessions in a row failed at once. Nothing more is started. Run the launcher again later: it goes on from here."
                    $stopAll = $true
                } else {
                    $holdUntil = (Get-Date).AddMinutes($RetryMinutes)
                    Write-Log "A session failed at once (a usage limit, or no connection). Waiting $RetryMinutes minutes before the next start ($waits of $MaxWaits)."
                }
            } else {
                $waits = 0
            }
        }
    }
    foreach ($run in @($running)) {                      # stopAll: let what is running come to its end
        $run.proc.WaitForExit()
        [void](Complete-Session $run $false)
        Save-State $state
    }
}
[void](Compare-Snapshot $before "the whole run")
Write-Log "END"
Show-Status $state $toolNames | ForEach-Object { Write-Host $_; Add-Content -LiteralPath $LogFile -Value $_ -Encoding UTF8 }
