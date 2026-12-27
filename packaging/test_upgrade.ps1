# Runs on the build machine only: installs an "older" version, then the new one, and checks the change-over.
param([string]$Old, [string]$New, [string]$Shots)
$ErrorActionPreference = 'Stop'
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$app = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{6B0A4B7E-3C0B-4B52-9D0F-7C1D0E5B2A61}_is1'
$dir = "$env:LOCALAPPDATA\Programs\arXiv to you"
$data = "$env:APPDATA\arXiv to you"
function Install-Old {
  Start-Process $Old '/VERYSILENT','/SUPPRESSMSGBOXES' -Wait
  if ((Get-ItemProperty $app).DisplayVersion -ne '0.9.0') { throw 'older version did not install' }
  Set-Content "$dir\left-by-old-version.txt" 'x'
  New-Item -Force -ItemType Directory $data | Out-Null
  Set-Content "$data\keep.txt" 'mine'
  New-Item -Force $run | Out-Null
  Set-ItemProperty $run 'arXiv to you' "`"$dir\arXiv to you.exe`" --background"
}
function Test-New([string]$how) {
  $v = (Get-ItemProperty $app).DisplayVersion
  if ($v -eq '0.9.0') { throw "${how}: older version still registered" }
  if (-not (Test-Path "$dir\arXiv to you.exe")) { throw "${how}: new version missing" }
  if ((Get-Content "$data\keep.txt") -ne 'mine') { throw "${how}: settings lost" }
  if ((Get-ItemProperty $run).'arXiv to you' -notlike "*$dir*") { throw "${how}: start-up entry lost" }
  "${how}: 0.9.0 -> $v, settings and start-up entry kept"
}
# 1. silent change-over, with the old version running
Install-Old
Start-Process "$dir\arXiv to you.exe" '--background'; Start-Sleep 5
$log = "$env:RUNNER_TEMP\setup.log"
$p = Start-Process $New '/VERYSILENT','/SUPPRESSMSGBOXES',"/LOG=`"$log`"" -Wait -PassThru
Select-String -Path $log -Pattern 'Closing the older|Uninstalling version|older version is gone' | ForEach-Object Line
if ($p.ExitCode -ne 0) { Get-Content $log -Tail 40; throw 'silent install failed' }
if (-not (Select-String -Path $log -Pattern 'Uninstalling version 0.9.0' -Quiet)) { throw 'the uninstall step did not run' }
Test-New 'silent'
Start-Process (Get-ItemProperty $app).UninstallString.Trim('"') '/VERYSILENT' -Wait; Start-Sleep 3
if (Test-Path "$dir\arXiv to you.exe") { throw 'uninstall left the app behind' }
# 2. the same by hand, photographing what a person sees
Install-Old
New-Item -Force -ItemType Directory $Shots | Out-Null
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$shell = New-Object -ComObject WScript.Shell
$p = Start-Process $New -PassThru
$after = 0
for ($i = 0; $i -lt 240 -and -not $p.HasExited; $i++) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen(0, 0, 0, 0, $bmp.Size)
  $bmp.Save(("{0}\{1:d3}.png" -f $Shots, $i)); $g.Dispose(); $bmp.Dispose()
  if ($i -in 6, 14 -and $shell.AppActivate('Setup - arXiv to you')) { $shell.SendKeys('{ENTER}') }
  # both pages are answered; a few pictures after the new version is registered show the last page
  if ((Get-ItemProperty $app -ErrorAction Ignore).DisplayVersion -notin $null, '0.9.0') { if (++$after -gt 12) { break } }
  Start-Sleep -Milliseconds 350
}
Get-Process 'arXivToYou-windows-setup*' -ErrorAction Ignore | Stop-Process -Force
Test-New 'by hand'
