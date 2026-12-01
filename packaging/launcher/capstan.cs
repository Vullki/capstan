// bin\capstan.exe for the GitHub installer build: runs ..\capstan-cli.exe in this same console
// with the exact arguments it was given, and exits with its exit code. Only bin\ goes on PATH,
// so typing `capstan` never finds the window app (Capstan.exe) instead.
// Built by packaging\build.ps1 with the .NET Framework compiler that ships with Windows.
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;

static class Launcher
{
    delegate bool CtrlHandler(int ctrlType);

    [DllImport("kernel32.dll")]
    static extern bool SetConsoleCtrlHandler(CtrlHandler handler, bool add);

    // Ctrl+C reaches the child too (same console); this process just keeps waiting for it to
    // pause and exit cleanly. A handler, not SetConsoleCtrlHandler(null, true): that flag would
    // be inherited and the child would ignore Ctrl+C as well.
    static readonly CtrlHandler Ignore = _ => true;

    static string RawArguments()
    {
        // The command line as typed, minus our own program name: quoting passes through untouched.
        string cmd = Environment.CommandLine;
        int i = 0;
        if (cmd.StartsWith("\""))
        {
            i = cmd.IndexOf('"', 1);
            i = i < 0 ? cmd.Length : i + 1;
        }
        else
        {
            while (i < cmd.Length && cmd[i] != ' ' && cmd[i] != '\t') i++;
        }
        return cmd.Substring(i).TrimStart(' ', '\t');
    }

    static int Main()
    {
        string bin = Path.GetDirectoryName(Process.GetCurrentProcess().MainModule.FileName);
        string cli = Path.Combine(Path.GetDirectoryName(bin), "capstan-cli.exe");
        if (!File.Exists(cli))
        {
            Console.Error.WriteLine("capstan: " + cli + " is missing. Reinstall Capstan.");
            return 1;
        }
        SetConsoleCtrlHandler(Ignore, true);
        var psi = new ProcessStartInfo(cli, RawArguments()) { UseShellExecute = false };
        using (var p = Process.Start(psi))
        {
            p.WaitForExit();
            return p.ExitCode;
        }
    }
}
