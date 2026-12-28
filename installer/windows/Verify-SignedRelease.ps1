# Run in a protected Windows SDK release job. Verify the one shared binary before copying it.
$ErrorActionPreference = 'Stop'
if ($env:SIGNER_SHA256 -notmatch '^[A-Fa-f0-9]{64}$' -or !$env:SIGNER_SUBJECT) {
    throw 'Missing approved publisher identity'
}
$version = (Get-Content bridge/version.json -Raw | ConvertFrom-Json).product
$name = "CodexLocalAccelerator-Setup-$version-x64.exe"
$file = Get-Item -LiteralPath "signed/$name"
$sig = Get-AuthenticodeSignature -LiteralPath $file.FullName
if ($sig.Status -ne 'Valid' -or !$sig.TimeStamperCertificate -or
    $sig.SignerCertificate.Subject -cne $env:SIGNER_SUBJECT -or
    $sig.SignerCertificate.GetCertHashString('SHA256') -ne $env:SIGNER_SHA256) {
    throw 'Publisher, chain or timestamp verification failed'
}
$tool = Get-ChildItem -Path 'C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe' |
    Sort-Object FullName -Descending | Select-Object -First 1
if (!$tool) { throw 'Install Windows SDK SignTool in the trusted runner' }
& $tool.FullName verify /pa /all /v /tw $file.FullName
if ($LASTEXITCODE -ne 0) { throw 'Untrusted, missing or invalid timestamp or signature' }

# Require the RFC 3161 attribute on the embedded PE signature.
Add-Type -AssemblyName System.Security.Cryptography.Pkcs
$bytes = [IO.File]::ReadAllBytes($file.FullName)
$pe = [BitConverter]::ToInt32($bytes, 60)
if ([BitConverter]::ToUInt16($bytes,$pe+24) -ne 0x20b) { throw 'Expected PE32+' }
$offset = [BitConverter]::ToInt32($bytes,$pe+24+112+32)
$length = [BitConverter]::ToInt32($bytes,$offset)
if ($offset -le 0 -or $length -lt 9 -or $offset+$length -gt $bytes.Length) { throw 'Invalid certificate table' }
$cms = [Security.Cryptography.Pkcs.SignedCms]::new()
$cms.Decode([byte[]]$bytes[($offset+8)..($offset+$length-1)])
if ($cms.SignerInfos.Count -ne 1 -or $cms.SignerInfos[0].Certificate.Thumbprint -ne $sig.SignerCertificate.Thumbprint -or
    $cms.SignerInfos[0].DigestAlgorithm.Value -ne '2.16.840.1.101.3.4.2.1' -or
    $cms.SignerInfos[0].UnsignedAttributes.Oid.Value -notcontains '1.3.6.1.4.1.311.3.3.1') {
    throw 'Require a SHA-256 signature with an RFC 3161 timestamp'
}
foreach ($target in @($name, $name.Replace('-Setup-', '-Uninstall-'))) {
    Copy-Item -LiteralPath $file.FullName -Destination "dist/$target" -Force
    if ((Get-FileHash "dist/$target").Hash -ne (Get-FileHash $file.FullName).Hash) { throw 'Signed bytes changed' }
}
$assets = @(Get-ChildItem dist -File | Where-Object Name -ne SHA256SUMS.txt | Sort-Object Name)
if ($assets.Count -ne 5) { throw 'Incorrect release file count' }
$assets | ForEach-Object { (Get-FileHash $_.FullName).Hash.ToLowerInvariant() + '  ' + $_.Name } |
    Set-Content dist/SHA256SUMS.txt -Encoding ascii
