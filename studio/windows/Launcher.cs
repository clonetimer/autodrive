using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
class Launcher {
 [STAThread] static int Main(string[] args) {
  string root=AppDomain.CurrentDomain.BaseDirectory;
  string studio=Path.Combine(root,"AutoDrive_R1_Studio");
  if(args.Length==1 && args[0]=="--check") return File.Exists(Path.Combine(studio,"studio.py")) && File.Exists(Path.Combine(studio,"install_studio.ps1")) ? 0 : 2;
  try {
   string marker=Path.Combine(studio,".installed-r1-1");
   if(!File.Exists(marker) || !File.Exists(Path.Combine(studio,@".venv\Scripts\python.exe"))) {
    if(MessageBox.Show("First launch downloads Python, MetaDrive and dependencies. Internet access is required. Missing Git for Windows will be installed using winget if available. Continue?","AutoDrive Studio",MessageBoxButtons.YesNo)!=DialogResult.Yes) return 1;
    using(var git=Process.Start(new ProcessStartInfo("powershell.exe","-NoProfile -Command \"if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) { if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) { exit 2 }; winget install --id Git.Git --exact --scope user --accept-package-agreements --accept-source-agreements; exit $LASTEXITCODE }\""){UseShellExecute=true})) {
     git.WaitForExit(); if(git.ExitCode!=0) throw new Exception("Git setup failed. Install Git for Windows or enable winget, then retry.");
    }
    string gitPath=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Programs\Git\cmd");
    Environment.SetEnvironmentVariable("PATH",gitPath+";"+Environment.GetEnvironmentVariable("PATH"));
    using(var p=Process.Start(new ProcessStartInfo("powershell.exe","-NoProfile -ExecutionPolicy Bypass -File \""+Path.Combine(studio,"install_studio.ps1")+"\""){WorkingDirectory=studio,UseShellExecute=true})) {
     p.WaitForExit(); if(p.ExitCode!=0) throw new Exception("Installation failed. See the installation console.");
    }
    File.WriteAllText(marker,"1.1");
   }
   var info=new ProcessStartInfo(Path.Combine(studio,@".venv\Scripts\python.exe"),"\""+Path.Combine(studio,"studio.py")+"\" --engine \""+Path.Combine(root,"r1_engine")+"\" --models \""+Path.Combine(studio,"models")+"\" --workspace \""+Path.Combine(root,"studio_runs")+"\" --port 0"){WorkingDirectory=studio,UseShellExecute=true};
   Process.Start(info); return 0;
  } catch(Exception e){MessageBox.Show(e.Message,"AutoDrive Studio",MessageBoxButtons.OK,MessageBoxIcon.Error);return 1;}
 }
}
