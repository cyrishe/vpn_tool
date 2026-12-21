$ErrorActionPreference = "Stop"
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
$name = "RegionalVPN-Managed"
$entry = Get-VpnConnection -Name $name -ErrorAction SilentlyContinue
if ($entry) {
    if ($entry.ConnectionStatus -ne "Disconnected") {
        & "$env:SystemRoot\System32\rasdial.exe" $name /disconnect | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Disconnect failed" }
    }
    Remove-VpnConnection -Name $name -Force
}
if ($request.action -eq "disconnect") { exit 0 }
if ($request.action -ne "connect") { throw "Invalid action" }
$p = $request.profile
# The only command-line input is this static script. The temporary secret arrives via stdin.
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public class RegionalRAS {
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    public struct Credentials {
        public int size;
        public int mask;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=257)] public string name;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=257)] public string password;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=16)] public string domain;
    }
    [DllImport("rasapi32.dll", CharSet=CharSet.Unicode)]
    public static extern int RasSetCredentials(string book, string entry, ref Credentials c, bool clear);
    public static void Save(string entry, string name, string password) {
        var c = new Credentials { size = Marshal.SizeOf(typeof(Credentials)), mask = 3, name=name, password=password };
        if (RasSetCredentials(null, entry, ref c, false) != 0) throw new Exception("RAS credential error");
    }
}
'@
$eap = New-EapConfiguration -UseWinlogonCredential:$false
Add-VpnConnection -Name $name -TunnelType Ikev2 -ServerAddress $p.Server -AuthenticationMethod Eap -EapConfigXmlStream $eap.EapConfigXmlStream -EncryptionLevel Required -RememberCredential -Force
try {
    Set-VpnConnectionIPsecConfiguration -ConnectionName $name -AuthenticationTransformConstants SHA256128 -CipherTransformConstants AES256 -EncryptionMethod AES256 -IntegrityCheckMethod SHA256 -PfsGroup None -DHGroup Group14 -Force
    [RegionalRAS]::Save($name, $p.Username, $p.Password)
    & "$env:SystemRoot\System32\rasdial.exe" $name | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "VPN connection failed" }
} catch {
    Remove-VpnConnection -Name $name -Force -ErrorAction SilentlyContinue
    throw
}
