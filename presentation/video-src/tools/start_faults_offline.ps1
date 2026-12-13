# Starts tools/run_faults_offline.py detached through WMI, so it keeps running when the agent or its shell stops
# (and offline: no network needed). Progress: logs/run_faults.log, logs/faults_status.json.
$here = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force (Join-Path $here 'logs') | Out-Null
$py = (Get-Command python).Source
$cmd = "`"$py`" -I `"$here\tools\run_faults_offline.py`""
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd; CurrentDirectory = $here }
"started pid $($r.ProcessId) (WMI return $($r.ReturnValue))"
