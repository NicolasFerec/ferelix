param(
    [Parameter(Mandatory)][ValidatePattern('^(\d{1,3}\.){3}\d{1,3}$')][string]$Tv,
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$Profile
)
$ErrorActionPreference = 'Stop'
$Sdk = if ($env:TIZEN_STUDIO) { $env:TIZEN_STUDIO } else { 'C:\tizen-studio' }
$env:Path = "$Sdk\tools;$Sdk\tools\ide\bin;$env:Path"
$Target = "${Tv}:26101"
$Dist = Join-Path $PSScriptRoot 'dist'
if (!(Test-Path "$Dist\config.xml")) { throw 'Dossier dist absent' }
Get-Command sdb,tizen | Out-Null
$OutDir = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $OutDir | Out-Null
try {
    sdb connect $Target
    $Devices = sdb devices
    if ($LASTEXITCODE -ne 0 -or !($Devices -match ('^' + [regex]::Escape($Target) + '\s+device\s'))) {
        throw 'TV absente. Verifiez le mode developpeur et Host PC IP.'
    }
    $WidgetDir = Join-Path $OutDir "widget"
    Copy-Item -LiteralPath $Dist -Destination $WidgetDir -Recurse
    tizen package -t wgt -s $Profile -o $OutDir -- $WidgetDir
    $Widgets = @(Get-ChildItem -Path $OutDir -Filter '*.wgt')
    if ($LASTEXITCODE -ne 0 -or $Widgets.Count -ne 1) { throw 'Verifiez le profil de signature.' }
    $WidgetName = $Widgets[0].Name
    tizen install -s $Target --name $WidgetName -- $OutDir
    if ($LASTEXITCODE -ne 0) { throw 'Verifiez le DUID et Permit to install applications.' }
    tizen run -s $Target -p FerelixTV1.Ferelix
    if ($LASTEXITCODE -ne 0) { throw 'Echec du lancement de Ferelix' }
} finally {
    Remove-Item -LiteralPath $OutDir -Recurse -Force
}
