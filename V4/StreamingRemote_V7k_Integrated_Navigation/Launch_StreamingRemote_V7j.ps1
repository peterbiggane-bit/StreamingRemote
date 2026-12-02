$ErrorActionPreference = "Stop"

try {
    $project = $PSScriptRoot
    $app = Join-Path $project "remote_v7.py"

    if (-not (Test-Path -LiteralPath $app)) {
        throw "StreamingRemote V7j source not found."
    }

    $python = Get-Command pythonw.exe -ErrorAction SilentlyContinue

    if (-not $python) {
        $python = Get-Command python.exe -ErrorAction Stop
    }

    Start-Process `
        -FilePath $python.Source `
        -ArgumentList ('"{0}"' -f $app) `
        -WorkingDirectory $project
}
catch {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show(
        $_.Exception.Message,
        "StreamingRemote Launcher Error",
        "OK",
        "Error"
    ) | Out-Null
}