$ErrorActionPreference = 'Stop'

$packageName   = $env:ChocolateyPackageName
$unzipLocation = Join-Path (Get-ToolsLocation) $packageName
$params        = Get-PackageParameters

$packageArgs = @{
  packageName    = $packageName
  unzipLocation  = $unzipLocation
  url64bit       = '{PACKAGE_URL}'
  checksum64     = '{PACKAGE_SHA256}'
  checksumType64 = 'sha256'
}

Install-ChocolateyZipPackage @packageArgs

# Zip root is GridPlayer/; hoist contents so the package dir is the app root
$nestedDir = Join-Path $unzipLocation '{APP_NAME}'
if (Test-Path -LiteralPath $nestedDir) {
  foreach ($item in Get-ChildItem -LiteralPath $nestedDir -Force) {
    $target = Join-Path $unzipLocation $item.Name

    # A folder is never moved onto one that is there: at an upgrade, the old
    # one goes first, but for the user's settings
    if (Test-Path -LiteralPath $target) {
      if ($item.Name -eq 'portable_data') { continue }
      Remove-Item -LiteralPath $target -Recurse -Force
    }

    Move-Item -LiteralPath $item.FullName -Destination $target
  }
  Remove-Item -LiteralPath $nestedDir -Recurse -Force
}

$exePath = Join-Path $unzipLocation '{APP_NAME}.exe'

Install-BinFile -Name '{APP_NAME}' -Path $exePath -UseStart

if ($params.DesktopIcon) {
  $desktopIcon = Join-Path ([Environment]::GetFolderPath('Desktop')) '{APP_NAME}.lnk'
  Write-Host -ForegroundColor White "Adding $desktopIcon"
  Install-ChocolateyShortcut -ShortcutFilePath $desktopIcon -TargetPath $exePath
}

if (-not $params.NoStart) {
  $startIcon = Join-Path ([Environment]::GetFolderPath('Programs')) '{APP_NAME}.lnk'
  Write-Host -ForegroundColor White "Adding $startIcon"
  Install-ChocolateyShortcut -ShortcutFilePath $startIcon -TargetPath $exePath
}
