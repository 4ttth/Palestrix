# PalestrIX guest monitor. Travels on the payload ISO next to the sample and is
# started by run.bat inside the throwaway VM. It starts the sample itself, so
# everything the sample spawns descends from this process, and records what
# happens as JSON lines in C:\PalestrIX\trace.bin.
#
# The host reads that file from the disk after the hard stop; nothing leaves the
# VM while it runs. trace.bin is preallocated in the template: overwriting
# existing clusters survives a power cut, while a new file's metadata may not.
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
$iso = Split-Path -Parent $MyInvocation.MyCommand.Path
$dir = 'C:\PalestrIX'
$limit = 3MB
New-Item -ItemType Directory -Force $dir | Out-Null
$fs = New-Object IO.FileStream("$dir\trace.bin", [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite, 4096, [IO.FileOptions]::WriteThrough)
$clock = [Diagnostics.Stopwatch]::StartNew()

function Note($kind, $data) {
    if ($fs.Position -gt $limit) { return }
    $data['k'] = $kind
    $data['t'] = [math]::Round($clock.Elapsed.TotalSeconds, 2)
    $bytes = [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -Compress -Depth 3 $data) + "`n")
    $fs.Write($bytes, 0, $bytes.Length)
}

Note 'monitor' @{ version = 1; user = $env:USERNAME }
$fs.Flush($true)

# A dead-end network. The bridge has no gateway, DHCP or DNS, and without an
# address and a route Windows drops outbound traffic before it reaches the
# wire, where the host captures it. The static neighbour entries make it send
# to two hardware addresses that do not exist: every attempt is visible and
# none is ever answered.
New-Item 'HKLM:\SYSTEM\CurrentControlSet\Control\Network\NewNetworkWindowOff' -Force | Out-Null  # no 'discoverable?' prompt
$nic = Get-NetAdapter -Physical | Where-Object Status -eq 'Up' | Select-Object -First 1
$up = $false
if ($nic) {
    $n = $nic.Name
    netsh interface ipv4 set address name="$n" static 10.66.6.10 255.255.255.0 10.66.6.1 | Out-Null
    netsh interface ipv4 set dnsservers name="$n" static 10.66.6.53 primary validate=no | Out-Null
    netsh interface ipv4 add neighbors "$n" 10.66.6.1 02-00-0a-42-06-01 | Out-Null
    netsh interface ipv4 add neighbors "$n" 10.66.6.53 02-00-0a-42-06-35 | Out-Null
    for ($i = 0; $i -lt 40 -and -not $up; $i++) {
        $a = Get-NetIPAddress -InterfaceIndex $nic.ifIndex -AddressFamily IPv4 | Where-Object IPAddress -eq '10.66.6.10'
        $up = [bool]($a -and $a.AddressState -eq 'Preferred')
        if (-not $up) { Start-Sleep -Milliseconds 250 }
    }
}
Note 'network' @{ ready = $up }

function Persistence {
    $found = @{}
    foreach ($key in 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Run', 'HKLM:\Software\Microsoft\Windows\CurrentVersion\RunOnce',
                     'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run', 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce',
                     'HKLM:\Software\Microsoft\Windows NT\CurrentVersion\Winlogon') {
        $item = Get-Item $key
        if ($item) { foreach ($name in $item.GetValueNames()) {
            if ($key -like '*Winlogon' -and $name -notin 'Shell', 'Userinit') { continue }
            $found["runkey|$key\$name"] = [string]$item.GetValue($name)
        } }
    }
    foreach ($s in [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SYSTEM\CurrentControlSet\Services').GetSubKeyNames()) { $found["service|$s"] = '' }
    foreach ($t in [IO.Directory]::GetFiles("$env:SystemRoot\System32\Tasks", '*', 'AllDirectories')) { if ($t -match '\\Microsoft\\Windows\\(UpdateOrchestrator|WindowsUpdate|Flighting)\\') { continue }; $found["task|$t"] = '' }
    $found
}

# Windows' own audit of process creation, with command lines. Polling a live
# process list instead loses the command line of anything that exits quickly.
New-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Policies\System\Audit' ProcessCreationIncludeCmdLine_Enabled -Value 1 -PropertyType DWord -Force | Out-Null
if (-not $?) {
    New-Item 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Policies\System\Audit' -Force | Out-Null
    New-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Policies\System\Audit' ProcessCreationIncludeCmdLine_Enabled -Value 1 -PropertyType DWord -Force | Out-Null
}
auditpol /set '/subcategory:{0CCE922B-69AE-11D9-BED3-505054503030}' /success:enable | Out-Null
$last = [long](Get-WinEvent -LogName Security -MaxEvents 1).RecordId
$watchers = foreach ($root in 'C:\Users', 'C:\ProgramData', 'C:\Windows') {
    $w = New-Object IO.FileSystemWatcher $root -Property @{ IncludeSubdirectories = $true; InternalBufferSize = 65536; NotifyFilter = 'FileName' }
    foreach ($e in 'Created', 'Deleted', 'Renamed') { Register-ObjectEvent $w $e -SourceIdentifier "file.$e.$root" | Out-Null }
    $w.EnableRaisingEvents = $true
    $w
}
$before = Persistence
$quiet = '\\AppData\\Local\\(Microsoft|Packages|ConnectedDevicesPlatform|D3DSCache)\\|\\AppData\\Roaming\\Microsoft\\Windows\\Recent|\\Windows\\(Prefetch|SoftwareDistribution|ServiceProfiles|Logs|servicing|WinSxS|System32\\(spp|wbem|LogFiles|winevt|sru|config|wdi|SleepStudy|Tasks))|\\ProgramData\\(Microsoft|USO|Package)|\\Temp\\(BIT|wct)[0-9A-F]+\.tmp$|\\Temp\\aria-debug-|\\__PSScriptPolicyTest'

# Start the sample the way a user would, with two exceptions that Explorer
# would only open in an editor or not at all.
$name = (Get-Content "$iso\target.txt" -TotalCount 1).Trim()
$sample = Join-Path $env:TEMP $name
Copy-Item -LiteralPath "$iso\sample\$name" $sample -Force
Set-ItemProperty -LiteralPath $sample IsReadOnly $false
Set-Location $env:TEMP
$file = $sample
$argv = $null
switch -Regex ($name) {
    '\.ps1$' { $file = 'powershell.exe'; $argv = "-NoProfile -ExecutionPolicy Bypass -File `"$sample`"" }
    '\.dll$' { $file = 'rundll32.exe'; $argv = "`"$sample`",#1" }
}
$tree = @{ [int]$PID = $true }
$problem = ''
$p = $null
try {
    if ($argv) { $p = Start-Process $file $argv -PassThru -ErrorAction Stop } else { $p = Start-Process $file -PassThru -ErrorAction Stop }
} catch { $problem = [string]$_.Exception.Message }
Note 'sample' @{ name = $name; started = ($problem -eq ''); pid = $(if ($p) { $p.Id } else { 0 }); error = $problem }
$fs.Flush($true)

$files = 0
$others = 0
$seen = @{}
$next = 0
while ($true) {
    $query = "*[System[EventID=4688 and EventRecordID>$last]]"
    foreach ($ev in @(Get-WinEvent -LogName Security -FilterXPath $query -Oldest)) {
        $last = [long]$ev.RecordId
        $f = $ev.Properties
        $id = [int]$f[4].Value
        $parent = [int]$f[7].Value
        if (-not $tree.ContainsKey($parent)) { $others++; continue }
        $tree[$id] = $true
        $path = [string]$f[5].Value
        $line = [string]$f[8].Value
        if ($line.Length -gt 1500) { $line = $line.Substring(0, 1500) }
        Note 'process' @{ pid = $id; ppid = $parent; image = [IO.Path]::GetFileName($path); path = $path; cmd = $line }
    }
    foreach ($ev in @(Get-Event)) {
        Remove-Event -EventIdentifier $ev.EventIdentifier
        if ($files -lt 400) {
            $path = [string]$ev.SourceEventArgs.FullPath
            $op = [string]$ev.SourceEventArgs.ChangeType
            if ($path -match $quiet -or $path -eq $sample -or $seen["$op$path"]) { continue }
            $seen["$op$path"] = $true
            $files++
            Note 'file' @{ op = $op; path = $path }
        }
    }
    if ($clock.Elapsed.TotalSeconds -ge $next) {
        $next = $clock.Elapsed.TotalSeconds + 3
        $now = Persistence
        foreach ($key in @($now.Keys)) {
            if (-not $before.ContainsKey($key) -or $before[$key] -ne $now[$key]) {
                $type, $where = $key -split '\|', 2
                Note 'persist' @{ type = $type; where = $where; value = $now[$key] }
            }
        }
        $before = $now
        Note 'alive' @{ others = $others }
    }
    $fs.Flush($true)
    Start-Sleep -Milliseconds 200
}
