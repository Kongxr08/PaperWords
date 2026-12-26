[CmdletBinding(SupportsShouldProcess)]
param()

$ErrorActionPreference = 'Stop'
$iconPath = Join-Path $PSScriptRoot 'PaperWords.ico'
$launcherPath = Join-Path $PSScriptRoot 'Start.cmd'
$desktopPath = [Environment]::GetFolderPath('DesktopDirectory')
$shell = New-Object -ComObject WScript.Shell
$links = @(Get-ChildItem -LiteralPath $desktopPath -Filter 'PaperWords*.lnk' -File |
    ForEach-Object { $shell.CreateShortcut($_.FullName) } |
    Where-Object { $_.TargetPath -eq $launcherPath })
if ($links.Count -ne 1) {
    throw 'Expected one PaperWords desktop shortcut pointing to this installation.'
}
if (-not (Test-Path -LiteralPath $iconPath -PathType Leaf)) {
    Write-Output 'Shortcut found. Waiting for PaperWords.ico. No changes made.'
    return
}
Add-Type -AssemblyName System.Drawing
$icon = [System.Drawing.Icon]::new($iconPath)
$icon.Dispose()
$link = $links[0]
if ($PSCmdlet.ShouldProcess($link.FullName, 'Set PaperWords icon')) {
    $link.IconLocation = "$iconPath,0"
    $link.Save()
}
