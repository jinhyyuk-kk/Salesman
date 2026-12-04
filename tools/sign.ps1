# Code-sign a file (Authenticode, SHA-256) - used by build-windows.yml.
# A real certificate (from a certificate company) makes Windows show
# "게시자: ..." instead of "알 수 없는 게시자". Without one this is skipped.
param(
  [Parameter(Mandatory = $true)][string[]]$Files,
  [string]$PfxBase64 = "",
  [string]$PfxPassword = "",
  [switch]$TestCert          # throwaway self-signed certificate: only proves this script works
)
$ErrorActionPreference = "Stop"
if ($TestCert) {
  $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=Jinix (test only)" `
    -CertStoreLocation Cert:\CurrentUser\My -NotAfter (Get-Date).AddDays(1)
  $ts = $null
} elseif ($PfxBase64) {
  $bytes = [Convert]::FromBase64String($PfxBase64)
  $cert = [System.Security.Cryptography.X509Certificates.X509Certificate2]::new($bytes, $PfxPassword)
  if (-not $cert.HasPrivateKey) { throw "the certificate file has no private key" }
  $ts = "http://timestamp.digicert.com"
} else {
  Write-Host "no code-signing certificate - not signed"
  exit 0
}
foreach ($f in $Files) {
  $opt = @{ FilePath = $f; Certificate = $cert; HashAlgorithm = "SHA256" }
  if ($ts) { $opt.TimestampServer = $ts }
  $r = Set-AuthenticodeSignature @opt
  $s = Get-AuthenticodeSignature $f
  Write-Host ("{0}: signer={1} status={2}" -f (Split-Path $f -Leaf), $s.SignerCertificate.Subject, $s.Status)
  if (-not $s.SignerCertificate) { throw "signing failed: $($r.StatusMessage)" }
  if (-not $TestCert -and $s.Status -ne "Valid") { throw "signature is not valid: $($s.StatusMessage)" }
}
if ($TestCert) { Remove-Item "Cert:\CurrentUser\My\$($cert.Thumbprint)" }
