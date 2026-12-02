using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
class Launcher {
 static string root, studio;
 static int Main(string[] args) {
  root=AppDomain.CurrentDomain.BaseDirectory;
  studio=Path.Combine(root,"AutoDrive_R1_Studio");
  if(args.Length==1 && args[0]=="--check-payload") return File.Exists(Path.Combine(studio,"studio.py")) && File.Exists(Path.Combine(studio,"install_studio.ps1")) ? 0 : 2;
  if(args.Length==1 && args[0]=="--check") return CheckInstalled();
  try {
   bool installOnly=args.Length==1 && args[0]=="--install-only";
   EnsureInstalled(!installOnly);
   if(installOnly) return CheckInstalled();
   string python=Path.Combine(studio,@".venv\Scripts\python.exe");
   string script=Path.Combine(studio,"studio.py");
   var info=new ProcessStartInfo(python,"\""+script+"\" --engine \""+Path.Combine(root,"r1_engine")+"\" --models \""+Path.Combine(studio,"models")+"\" --workspace \""+Path.Combine(root,"studio_runs")+"\" --port 0"){WorkingDirectory=studio,UseShellExecute=true};
   Process.Start(info); return 0;
  } catch(Exception e){MessageBox.Show(e.Message,"AutoDrive Studio",MessageBoxButtons.OK,MessageBoxIcon.Error);return 1;}
 }
 static int CheckInstalled() {
  string python=Path.Combine(studio,@".venv\Scripts\python.exe");
  string engine=Path.Combine(root,"r1_engine");
  string models=Path.Combine(studio,"models");
  return File.Exists(Path.Combine(studio,"studio.py")) &&
   File.Exists(Path.Combine(studio,"install_studio.ps1")) &&
   File.Exists(python) && Directory.Exists(Path.Combine(engine,".git")) &&
   Directory.Exists(models) && File.Exists(Path.Combine(studio,".installed-r1-1")) ? 0 : 2;
 }
 static void EnsureInstalled(bool interactive) {
  string marker=Path.Combine(studio,".installed-r1-1");
  if(File.Exists(marker) && File.Exists(Path.Combine(studio,@".venv\Scripts\python.exe")) &&
     Directory.Exists(Path.Combine(root,"r1_engine"))) return;
  if(interactive && MessageBox.Show("First launch downloads Python, MetaDrive and dependencies. Internet access is required. Missing Git for Windows will be installed using winget if available. Continue?","AutoDrive Studio",MessageBoxButtons.YesNo)!=DialogResult.Yes)
   throw new Exception("First-run setup was cancelled.");
  using(var git=Process.Start(new ProcessStartInfo("powershell.exe","-NoProfile -Command \"if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) { if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) { exit 2 }; winget install --id Git.Git --exact --scope user --accept-package-agreements --accept-source-agreements; exit $LASTEXITCODE }\""){UseShellExecute=true})) {
   git.WaitForExit(); if(git.ExitCode!=0) throw new Exception("Git setup failed. Install Git for Windows or enable winget, then retry.");
  }
  string localGit=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Programs\Git\cmd");
  string programGit=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),@"Git\cmd");
  Environment.SetEnvironmentVariable("PATH",localGit+";"+programGit+";"+Environment.GetEnvironmentVariable("PATH"));
  using(var p=Process.Start(new ProcessStartInfo("powershell.exe","-NoProfile -ExecutionPolicy Bypass -File \""+Path.Combine(studio,"install_studio.ps1")+"\""){WorkingDirectory=studio,UseShellExecute=true})) {
   p.WaitForExit(); if(p.ExitCode!=0) throw new Exception("Installation failed. Fix the reported issue and launch AutoDrive Studio again.");
  }
  File.WriteAllText(marker,"1.1");
 }
}
