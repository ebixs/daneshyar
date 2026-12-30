# یک بار اجرا: میانبر «سامانه دانشیار» روی دسکتاپ ویندوز (D-95، D-96)
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$Project = Split-Path $PSScriptRoot -Parent
$Desktop = [Environment]::GetFolderPath("Desktop")
$Name = "سامانه دانشیار"
$Lnk = Join-Path $Desktop "$Name.lnk"
# WScript.Shell روی ویندوزی که زبان non-Unicode آن فارسی نیست، حروف فارسی مسیر را «?» ذخیره می‌کند؛
# برای همین مستقیم از IShellLinkW (یونیکد) استفاده می‌شود (D-97)
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class RdShortcut {
  [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IShellLinkW {
    void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder f, int c, IntPtr d, int fl);
    void GetIDList(out IntPtr p); void SetIDList(IntPtr p);
    void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int c);
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string s);
    void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int c);
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string s);
    void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int c);
    void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string s);
    void GetHotkey(out short h); void SetHotkey(short h);
    void GetShowCmd(out int i); void SetShowCmd(int i);
    void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int c, out int i);
    void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string s, int i);
    void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string s, int r);
    void Resolve(IntPtr h, int f);
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string s);
  }
  [ComImport, Guid("00021401-0000-0000-C000-000000000046")] class ShellLink {}
  public static void Create(string lnk, string target, string args, string workDir, string icon, string desc) {
    var l = (IShellLinkW)new ShellLink();
    l.SetPath(target); l.SetArguments(args); l.SetWorkingDirectory(workDir);
    l.SetIconLocation(icon, 0); l.SetDescription(desc);
    ((System.Runtime.InteropServices.ComTypes.IPersistFile)l).Save(lnk, true);
  }
}
"@
try {
  [RdShortcut]::Create($Lnk,
    (Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"),
    "-NoProfile -ExecutionPolicy Bypass -File `"$Project\start.ps1`"",
    $Project,
    "$Project\launcher\icon.ico",
    "باز کردن سامانه دانشیار (با دریافت آخرین تغییرات)")
  Write-Host ""
  Write-Host "✔ میانبر «$Name» روی دسکتاپ ساخته شد. از این به بعد فقط روی آن دوبار کلیک کنید." -ForegroundColor Green
} catch {
  Write-Host "!! ساخت میانبر ممکن نشد: $($_.Exception.Message)" -ForegroundColor Red
  Write-Host "   مسیر دسکتاپ: $Desktop"
}
Write-Host ""; Read-Host "Enter برای بستن" | Out-Null
