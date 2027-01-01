using System.Runtime.InteropServices;
using System.Text;
using Lighthouse.Core;

namespace Lighthouse.App;

/// <summary>Asks Windows which ICC profile the monitor a window is on has.</summary>
internal static class ScreenProfile
{
    [StructLayout(LayoutKind.Sequential)]
    private struct Box { public int Left, Top, Right, Bottom; }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct MonitorInfo
    {
        public int Size;
        public Box Monitor, Work;
        public uint Flags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string Device;
    }

    [DllImport("user32.dll")] private static extern nint MonitorFromWindow(nint window, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern bool GetMonitorInfo(nint monitor, ref MonitorInfo info);
    [DllImport("gdi32.dll", CharSet = CharSet.Unicode)] private static extern nint CreateDC(string? driver, string device, string? output, nint data);
    [DllImport("gdi32.dll", CharSet = CharSet.Unicode)] private static extern bool GetICMProfile(nint dc, ref uint size, StringBuilder path);
    [DllImport("gdi32.dll")] private static extern bool DeleteDC(nint dc);

    /// <summary>Note the profile of the monitor `window` is on.</summary>
    public static void Read(nint window)
    {
        const uint nearest = 2;
        var info = new MonitorInfo { Size = Marshal.SizeOf<MonitorInfo>(), Device = "" };
        if (!GetMonitorInfo(MonitorFromWindow(window, nearest), ref info)) return;
        var dc = CreateDC(null, info.Device, null, 0);
        if (dc == 0) return;
        var size = 1024u;
        var path = new StringBuilder((int)size);
        ScreenColor.Profile = GetICMProfile(dc, ref size, path) ? ScreenColor.FromPath(path.ToString()) : "";
        DeleteDC(dc);
    }
}
