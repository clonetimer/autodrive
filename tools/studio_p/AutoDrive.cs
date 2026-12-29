// Compile with the .NET Framework compiler available on Windows x64.
using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;

static class AutoDrive {
    [STAThread]
    static int Main(string[] args) {
        bool check = args.Length > 0 && args[0] == "--smoke";
        bool longRoute = check && args.Length == 2 && args[1] == "--long";
        if (args.Length != 0 && !(check && args.Length == 1) && !longRoute) {
            Console.Error.WriteLine("Usage: AutoDrive.exe [--smoke [--long]]");
            return 2;
        }
        bool owned = false;
        using (var mutex = new Mutex(false, @"Local\AutoDrive.Studio.23P")) {
            try {
                if (!check) {
                    try { owned = mutex.WaitOne(0); } catch (AbandonedMutexException) { owned = true; }
                    if (!owned) {
                        MessageBox.Show("Studio 正在运行，请查看已打开的终端窗口。", "AutoDrive");
                        return 1;
                    }
                }
                var path = AppDomain.CurrentDomain.BaseDirectory;
                var python = Path.Combine(path, "runtime", "python.exe");
                if (!File.Exists(python)) throw new FileNotFoundException("请先将整个 ZIP 解压至本地文件夹。");
                var proc = new ProcessStartInfo(python);
                proc.WorkingDirectory = path;
                proc.UseShellExecute = false;
                proc.Arguments = check ? "-s studio\\smoke_drive.py" + (longRoute ? " --long" : "")
                    : "-s studio\\studio.py --port 0 --workspace \"" +
                    Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                        "AutoDrive", "Studio-P", "runs") + "\"";
                proc.EnvironmentVariables.Remove("PYTHONHOME");
                proc.EnvironmentVariables.Remove("PYTHONPATH");
                proc.EnvironmentVariables.Remove("PYTHONOPTIMIZE");
                proc.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
                proc.EnvironmentVariables["PYTHONUTF8"] = "1";
                proc.EnvironmentVariables["MPLBACKEND"] = "Agg";
                proc.EnvironmentVariables["PATH"] = Path.Combine(path,"runtime") + ";" + proc.EnvironmentVariables["PATH"];
                if (!check) Console.WriteLine("AutoDrive Studio R2.3-P | Keep this window open. Ctrl+C to exit.");
                using (var child = Process.Start(proc)) {
                    Console.CancelKeyPress += delegate(object obj, ConsoleCancelEventArgs key) { key.Cancel = true; };
                    child.WaitForExit();
                    if (child.ExitCode != 0 && !check && !Console.IsInputRedirected) {
                        Console.WriteLine("Startup failed. Press Enter to close.");
                        Console.ReadLine();
                    }
                    return child.ExitCode;
                }
            } catch (Exception e) {
                if (!check) MessageBox.Show(e.Message, "AutoDrive");
                Console.Error.WriteLine(e);
                return 1;
            } finally {
                if (owned) mutex.ReleaseMutex();
            }
        }
    }
}
