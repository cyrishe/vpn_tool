# Windows PowerShell 5.1. Only handles per-user profiles owned by this
# installation. The VPN credentials never pass through PowerShell.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
$name = $request.name
if ($name -cnotmatch '^RegionalVPN-[0-9a-f]{12}$') { throw 'Invalid profile' }
$entry = Get-VpnConnection -Name $name -ErrorAction SilentlyContinue
if ($request.action -notin 'connect','disconnect') { throw 'Invalid action' }
if ($entry) {
    if ($entry.ConnectionStatus -ne 'Disconnected') {
        & "$env:SystemRoot\System32\rasdial.exe" $name /disconnect | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Disconnect failed' }
    }
    Remove-VpnConnection -Name $name -Force
}
if ($request.action -eq 'disconnect') { exit 0 }
$eap = New-EapConfiguration -UseWinlogonCredential:$false
Add-VpnConnection -Name $name -TunnelType Ikev2 -ServerAddress $request.server -AuthenticationMethod Eap -EapConfigXmlStream $eap.EapConfigXmlStream -EncryptionLevel Required -SplitTunneling:$false -Force
try {
    Set-VpnConnectionIPsecConfiguration -ConnectionName $name -AuthenticationTransformConstants SHA256128 -CipherTransformConstants AES256 -EncryptionMethod AES256 -IntegrityCheckMethod SHA256 -PfsGroup None -DHGroup Group14 -Force
} catch {
    Remove-VpnConnection -Name $name -Force -ErrorAction SilentlyContinue
    throw
}
