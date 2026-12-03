# Detached helper for the running render (started before render_faults.py wrote the plain DONE
# marker): when fault-scenario-<fault>/fs-<fault>.DONE appears, create the empty DONE file the
# edit's offline runner waits for. Exits when all four have one.
$root = 'C:\dev\airc-deck\presentation\assets\renders\clips'
$faults = 'estop', 'door', 'bridge', 'binfull'
while ($true) {
    $left = 0
    foreach ($f in $faults) {
        $dir = Join-Path $root "fault-scenario-$f"
        if (Test-Path (Join-Path $dir "fs-$f.DONE")) {
            if (-not (Test-Path (Join-Path $dir 'DONE'))) { New-Item -ItemType File (Join-Path $dir 'DONE') | Out-Null }
        } else { $left++ }
    }
    if ($left -eq 0) { break }
    Start-Sleep -Seconds 5
}
