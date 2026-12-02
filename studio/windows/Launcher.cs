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
    if(MessageBox.Show("First launch downloads Python, MetaDrive and dependencies. Internet access and Git for Windows are required. Continue?","AutoDrive Studio",MessageBoxButtons.YesNo)!=DialogResult.Yes) return 1;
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
