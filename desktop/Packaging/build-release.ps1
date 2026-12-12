#Requires -Version 7.3
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^\d+\.\d+\.\d+$')]
    [string] $Version,

    [Parameter(Mandatory)]
    [string] $ApiBaseUrl,

    [Parameter(Mandatory)]
    [string] $InnoCompiler,

    [string] $OutputDirectory = (Join-Path $PSScriptRoot "../../.local/desktop-release/$Version"),

    [switch] $IncludeLinuxPackage
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

$api = $null
if (![Uri]::TryCreate($ApiBaseUrl, [UriKind]::Absolute, [ref] $api) -or
    $api.Scheme -notin 'http', 'https' -or $api.UserInfo -or $api.Query -or $api.Fragment -or
    $api.AbsolutePath.TrimEnd('/') -notmatch '^(?:/[A-Za-z0-9._~-]+)*/api/v1$') {
    throw 'Set ApiBaseUrl to an HTTP(S) URL ending in /api/v1/, without credentials, a query or a fragment.'
}
$apiUrl = $api.AbsoluteUri.TrimEnd('/') + '/'
$compiler = (Resolve-Path -LiteralPath $InnoCompiler).Path
$output = (New-Item -ItemType Directory -Force -Path $OutputDirectory).FullName
$build = Join-Path $output 'build'
$assets = (New-Item -ItemType Directory -Force -Path (Join-Path $output 'downloads')).FullName
$windows = Join-Path $build 'win-x64'
$linux = Join-Path $build 'linux-x64'

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $publishArguments = @(
        'publish', 'CompanyBrain.Client.csproj', '--configuration', 'Release', '--self-contained', 'true',
        '--artifacts-path', (Join-Path $build 'dotnet'),
        "-p:Version=$Version", "-p:CompanyBrainApiBaseUrl=$apiUrl", '-p:DebugType=none', '-p:DebugSymbols=false'
    )

    dotnet @publishArguments --runtime win-x64 --output $windows
    & $compiler '/Qp' "/DReleaseVersion=$Version" "/DPublishDir=$windows" "/O$assets" (Join-Path $PSScriptRoot 'CompanyBrain.iss')

    dotnet @publishArguments --runtime linux-x64 --output $linux `
        -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true
    $linuxBinary = "Company-Brain-$Version-linux-x64"
    Copy-Item -LiteralPath (Join-Path $linux 'CompanyBrain.Client') -Destination (Join-Path $assets $linuxBinary)

    $releaseFiles = @("Company-Brain-$Version-windows-x64-setup.exe", $linuxBinary)
    if ($IncludeLinuxPackage) {
        $deb = "company-brain-desktop_${Version}_amd64.deb"
        $binaryPath = wsl.exe --exec wslpath -u (Join-Path $assets $linuxBinary)
        $packagePath = wsl.exe --exec wslpath -u (Join-Path $assets $deb)
        wsl.exe --cd $PSScriptRoot --exec sh ./build-linux-package.sh $Version $binaryPath $packagePath
        $releaseFiles += $deb
    }

    $checksums = foreach ($file in $releaseFiles) {
        $hash = (Get-FileHash -LiteralPath (Join-Path $assets $file)).Hash.ToLowerInvariant()
        "$hash  $file"
    }
    Set-Content -LiteralPath (Join-Path $assets 'SHA256SUMS.txt') -Value $checksums -Encoding ascii
    Get-Item -LiteralPath ($releaseFiles | ForEach-Object { Join-Path $assets $_ })
} finally {
    Pop-Location
}
