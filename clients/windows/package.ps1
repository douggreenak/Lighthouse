<#
.SYNOPSIS
  Build a folder (and zip) that runs Lighthouse on Windows with nothing installed.
.PARAMETER EngineDir
  An installed engine tree: a folder with bin\lighthouse-engine.exe, lib and share (the output of
  `ninja install`, or the folder the CI installer puts it in).
.PARAMETER Out
  The zip to write. The folder it was made from is left beside it, named like the zip without the extension.
#>
param(
  [Parameter(Mandatory)][string]$EngineDir,
  [string]$Out = "Lighthouse-windows.zip",
  [string]$Version = ""   # e.g. 0.5.0, from the release tag; the running app compares it with the newest release
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$engineExe = Join-Path $EngineDir "bin\lighthouse-engine.exe"
if (-not (Test-Path $engineExe)) { throw "no bin\lighthouse-engine.exe in $EngineDir" }
$outZip = [IO.Path]::GetFullPath($Out)
$stage = [IO.Path]::ChangeExtension($outZip, $null).TrimEnd('.')
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }

$verArg = if ($Version) { "-p:Version=$Version" } else { "-p:LighthouseUnversioned=1" }
dotnet publish (Join-Path $here "Lighthouse.App\Lighthouse.App.csproj") -c Release -r win-x64 -p:Platform=x64 $verArg `
  --self-contained -o $stage
if ($LASTEXITCODE -ne 0) { throw "dotnet publish failed" }

$engineDest = Join-Path $stage "engine"
New-Item -ItemType Directory $engineDest | Out-Null
Copy-Item (Join-Path $EngineDir "*") $engineDest -Recurse
# debug symbols (about 40 MB) and the engine installer's own uninstaller are not needed to run, and they would be
# downloaded again with every update
Get-ChildItem $engineDest -Recurse -Directory -Filter ".debug" | Remove-Item -Recurse -Force
Get-ChildItem $engineDest -File | Where-Object { $_.Name -like "unins*" } | Remove-Item -Force

if (Test-Path $outZip) { Remove-Item $outZip }
Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $outZip
"{0}: {1:N0} MB" -f $outZip, ((Get-Item $outZip).Length / 1MB)
