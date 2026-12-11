[CmdletBinding(DefaultParameterSetName='Build')]
param(
    [Parameter(Mandatory)][string]$GamePak,
    [Parameter(Mandatory)][string]$Repak,
    [Parameter(Mandatory, ParameterSetName='Build')][string]$UAssetGUI,
    [Parameter(ParameterSetName='Build')][string]$Python = 'python',
    [Parameter(Mandatory, ParameterSetName='Check')][switch]$CheckCompatibility
)
$ErrorActionPreference = 'Stop'
$asset = 'FSD/Content/WeaponsNTools/AssaultRifle/WPN_AssaultRifle'
$temp = Join-Path ([IO.Path]::GetTempPath()) ('GK2HoldBurst-' + [guid]::NewGuid())
[void][IO.Directory]::CreateDirectory($temp)
$output = Join-Path $PSScriptRoot 'GK2HoldBurst_v7_P.pak'
$patcher = Join-Path $PSScriptRoot 'patch_gk2_blueprint.py'
& $Repak unpack $GamePak -o "$temp/original" -i "$asset.uasset" -i "$asset.uexp"
if ($LASTEXITCODE) { throw 'Weapon extraction failed' }
if ((Get-FileHash "$temp/original/$asset.uasset").Hash -ne '3AF520640F719A2488521017FA1D308E188CE6EFC452D3E69F01126E1C843F52' -or
    (Get-FileHash "$temp/original/$asset.uexp").Hash -ne 'A26AC906DB15FAAA129649A267DF2A5FEC349BCC1D0344AE045F59FE16870B6F') {
    throw 'Unknown weapon revision. Inspect the current game build first.'
}
if ($CheckCompatibility) {
    Write-Output 'Both stock GK2 asset hashes match the tested revision.'
    return
}
& $UAssetGUI tojson "$temp/original/$asset.uasset" "$temp/original.json" VER_UE4_27 | Out-Null
& $Python $patcher patch "$temp/original.json" "$temp/patched.json"
if ($LASTEXITCODE) { throw 'Blueprint patch failed' }
[void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName("$temp/stage/$asset.uasset"))
& $UAssetGUI fromjson "$temp/patched.json" "$temp/stage/$asset.uasset" | Out-Null
if (!(Test-Path "$temp/stage/$asset.uexp")) { throw 'Missing cooked weapon export' }
& $Repak pack "$temp/stage" "$temp/test.pak"
if ($LASTEXITCODE) { throw 'Packaging failed' }
& $Repak unpack "$temp/test.pak" -o "$temp/check"
if ($LASTEXITCODE) { throw 'Package verification failed' }
& $UAssetGUI tojson "$temp/check/$asset.uasset" "$temp/readback.json" VER_UE4_27 | Out-Null
& $Python $patcher verify "$temp/original.json" "$temp/readback.json"
if ($LASTEXITCODE) { throw 'Blueprint verification failed' }
[IO.File]::WriteAllBytes($output, [IO.File]::ReadAllBytes("$temp/test.pak"))
Write-Output $output
