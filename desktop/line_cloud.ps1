# Run The Line (the PC notification bar) against the cloud copy of Unequal instead of this PC's own backend.
#   powershell -ExecutionPolicy Bypass -File desktop\line_cloud.ps1
# The address and access token come from backend\data\ec2\connection.json (gitignored), never from this file.
$root = Split-Path -Parent $PSScriptRoot
$conn = Get-Content (Join-Path $root "backend\data\ec2\connection.json") -Raw | ConvertFrom-Json
$domain = ($conn.host -replace '\.', '-') + ".sslip.io"
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'the_line\.py' -and $_.Name -match 'python' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }          # only one bar at a time
Start-Sleep 1
$env:UNEQUAL_URL = "https://$domain"
$env:APP_TOKEN = $conn.app_token
$py = Join-Path $root "desktop\.venv\Scripts\python.exe"
Start-Process -FilePath $py -ArgumentList "the_line.py" -WorkingDirectory (Join-Path $root "desktop") -WindowStyle Hidden
Write-Output "The Line now talks to https://$domain"
