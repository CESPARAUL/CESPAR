# CESPAR weather station uploader - runs on the WeatherLink PC.
#
# Every run (Task Scheduler, every 15 minutes): ask the website which months
# it has and how big each loaded copy was, then send any YYYY-MM.wlk in the
# WeatherLink station folder that is missing there or has grown since.
# WeatherLink appends to the current month each time it downloads from the
# console, so the current month is re-sent whenever it grows; the website
# only adds the new readings. Missed runs (power or internet down) catch up
# on the next one.
#
# Windows PowerShell 5.1, nothing to install. Settings come from
# C:\CESPAR\weather_uploader.env:
#     CESPAR_API=https://cespar-api.onrender.com/api
#     CESPAR_STATION_TOKEN=...
#     CESPAR_DATA_DIR=C:\WeatherLink\CESPARAU
#     CESPAR_SINCE=2026-11        # oldest month to send (optional)
# Log: C:\CESPAR\weather_uploader.log (last 2000 lines kept).

$ErrorActionPreference = "Stop"
$Home_ = "C:\CESPAR"
$EnvFile = Join-Path $Home_ "weather_uploader.env"
$LogFile = Join-Path $Home_ "weather_uploader.log"

function Log($msg) {
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Add-Content -Path $LogFile -Value $line
    Write-Output $line
}

function Trim-Log {
    if ((Test-Path $LogFile) -and (Get-Item $LogFile).Length -gt 400KB) {
        $keep = Get-Content $LogFile -Tail 2000
        Set-Content -Path $LogFile -Value $keep
    }
}

# One run at a time: a slow upload must not overlap the next scheduled run.
$mutex = New-Object System.Threading.Mutex($false, "Global\CesparWeatherUploader")
if (-not $mutex.WaitOne(0)) { Log "another upload run is still going - skipping this one"; exit 0 }

try {
    Trim-Log
    $conf = @{}
    if (Test-Path $EnvFile) {
        foreach ($line in Get-Content $EnvFile) {
            $line = $line.Trim()
            if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
                $k, $v = $line.Split("=", 2)
                $conf[$k.Trim()] = $v.Trim()
            }
        }
    }
    $api = ($(if ($conf["CESPAR_API"]) { $conf["CESPAR_API"] } else { "https://cespar-api.onrender.com/api" })).TrimEnd("/")
    $token = $conf["CESPAR_STATION_TOKEN"]
    $dataDir = $(if ($conf["CESPAR_DATA_DIR"]) { $conf["CESPAR_DATA_DIR"] } else { "C:\WeatherLink\CESPARAU" })
    $since = $conf["CESPAR_SINCE"]
    if (-not $token) { Log "CESPAR_STATION_TOKEN is not set in $EnvFile"; exit 1 }

    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Add-Type -AssemblyName System.Net.Http
    $client = New-Object System.Net.Http.HttpClient
    $client.Timeout = [TimeSpan]::FromMinutes(5)
    $client.DefaultRequestHeaders.Add("X-Station-Token", $token)

    # The free API host sleeps when idle; the first call can take a minute.
    $manifest = $null
    foreach ($attempt in 1..3) {
        try {
            $res = $client.GetAsync("$api/weather/station/manifest").Result
            if (-not $res.IsSuccessStatusCode) { throw "manifest HTTP $([int]$res.StatusCode)" }
            $manifest = ($res.Content.ReadAsStringAsync().Result | ConvertFrom-Json).months
            break
        } catch {
            Log "manifest attempt $attempt failed: $($_.Exception.Message)"
            Start-Sleep -Seconds 30
        }
    }
    if ($null -eq $manifest) { Log "website unreachable - will retry next run"; exit 1 }

    $files = Get-ChildItem -Path $dataDir -Filter "*.wlk" | Where-Object { $_.Name -match '^\d{4}-\d{2}\.wlk$' } | Sort-Object Name
    $sent = 0
    foreach ($f in $files) {
        $month = $f.BaseName
        if ($since -and $month -lt $since) { continue }
        $have = $manifest.$month
        if ($null -ne $have -and $f.Length -le [int64]$have) { continue }

        # WeatherLink may have the file open; read it without locking it.
        $stream = [IO.File]::Open($f.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
        try {
            $bytes = New-Object byte[] $stream.Length
            $read = 0
            while ($read -lt $bytes.Length) {
                $n = $stream.Read($bytes, $read, $bytes.Length - $read)
                if ($n -le 0) { break }
                $read += $n
            }
        } finally { $stream.Dispose() }

        $form = New-Object System.Net.Http.MultipartFormDataContent
        $content = New-Object System.Net.Http.ByteArrayContent(, $bytes)
        $content.Headers.ContentType = [System.Net.Http.Headers.MediaTypeHeaderValue]::Parse("application/octet-stream")
        $form.Add($content, "file", $f.Name)
        try {
            $res = $client.PostAsync("$api/weather/station/upload", $form).Result
            $body = $res.Content.ReadAsStringAsync().Result
            if ($res.IsSuccessStatusCode) {
                $r = $body | ConvertFrom-Json
                Log ("{0}: {1} ({2} readings, {3} new)" -f $f.Name, $r.status, $r.readings, $r.newReadings)
                $sent++
            } else {
                Log ("{0}: upload failed HTTP {1} {2}" -f $f.Name, [int]$res.StatusCode, $body)
            }
        } catch {
            Log ("{0}: upload error {1}" -f $f.Name, $_.Exception.Message)
        } finally { $form.Dispose() }
    }
    if ($sent -eq 0) { Log "up to date" }
} finally {
    $mutex.ReleaseMutex()
}
