using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("Codex Local Accelerator")]
[assembly: AssemblyCompany("statist1c")]
[assembly: AssemblyVersion("ASSEMBLY_VERSION.0")]
[assembly: AssemblyInformationalVersion("PRODUCT_VERSION")]

class Wizard : Form {
    const string NameText = "Codex Local Accelerator";
    const string VersionText = "PRODUCT_VERSION";
    static string source, stage, python, mode, home, folder, models, endpoint, context;
    static bool silent, restore;
    static HashSet<string> flags = new HashSet<string>();
    static int exitCode = 1;
    static string log = Path.Combine(Path.GetTempPath(),"CodexLocalAccelerator-setup.log");
    TextBox details = new TextBox(), location = new TextBox();
    Button next = new Button(), back = new Button();
    ProgressBar progress = new ProgressBar();
    FlowLayoutPanel choices = new FlowLayoutPanel();
    Label heading = new Label(), sub = new Label();
    int page;
    bool running, showingError;
    static string Quote(string s) {
        if (s.IndexOf('"')>=0 || s.IndexOf('\n')>=0) throw new Exception("Invalid path");
        return "\""+s.TrimEnd('\\')+"\"";
    }
    static string Extract() {
        string dir=Path.Combine(Path.GetTempPath(),"cla-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        using (var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"))
        using (var zip=new ZipArchive(stream,ZipArchiveMode.Read)) {
            long length=0;
            foreach (var item in zip.Entries) {
                string dest=Path.GetFullPath(Path.Combine(dir,item.FullName));
                if (!dest.StartsWith(dir+"\\",StringComparison.OrdinalIgnoreCase) || item.FullName.Contains(":")
                    || (length+=item.Length)>33554432) throw new Exception("Invalid embedded payload");
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                item.ExtractToFile(dest);
            }
        }
        return dir;
    }
    static string FindPython() {
        foreach(string raw in (Environment.GetEnvironmentVariable("PATH")??"").Split(';')){
            string dir=raw.Trim(' ','"');
            if (dir.Length<3 || dir[1]!=':' || dir[2]!='\\' || dir.EndsWith("WindowsApps",StringComparison.OrdinalIgnoreCase)) continue;
            string file=Path.Combine(dir,"python.exe");
            if (!File.Exists(file)) continue;
            var info=new ProcessStartInfo(file,"-I -B -S -c \"import sys,sqlite3;sys.exit(sys.version_info<(3,11))\"");
            info.UseShellExecute=false; info.CreateNoWindow=true; info.WorkingDirectory=stage;
            using(var check=Process.Start(info))
                if(check.WaitForExit(6000) && check.ExitCode==0) return file;
        }
        throw new Exception("Install Python 3.11 or newer from python.org/downloads/windows, include it on PATH and reopen Setup.");
    }
    static string Execute(string action) {
        if(!Environment.Is64BitOperatingSystem) throw new Exception("Windows x64 is required.");
        if(python==null) python=FindPython();
        var args=new StringBuilder("-I -B -S unified.py "+action+" --setup "+Quote(source));
        if(home!=null) args.Append(" --home "+Quote(home));
        if(folder!=null) args.Append(" --directory "+Quote(folder));
        if(models!=null) args.Append(" --models "+Quote(models));
        if(endpoint!=null) args.Append(" --endpoint "+Quote(endpoint));
        if(context!=null) args.Append(" --context "+Quote(context));
        if(action!="probe") foreach(string flag in flags) args.Append(" --"+flag);
        var proc=new ProcessStartInfo(python,args.ToString());
        proc.UseShellExecute=false; proc.CreateNoWindow=true; proc.WorkingDirectory=stage;
        proc.RedirectStandardOutput=true; proc.RedirectStandardError=true;
        proc.StandardOutputEncoding=Encoding.UTF8;
        using(var p=Process.Start(proc)){
            var error=p.StandardError.ReadToEndAsync();
            string output=p.StandardOutput.ReadToEnd();
            p.WaitForExit();
            error.Wait();
            string text=output.Trim().Replace("\r\n","\n").Replace("\n","\r\n");
            if(action!="probe" || p.ExitCode!=0)
                File.WriteAllText(log, DateTime.UtcNow.ToString("s")+" "+action+" exit="+p.ExitCode+"\r\n"+text);
            if(p.ExitCode!=0) throw new Exception(text.Length>0?text:"The maintenance operation failed. Check prerequisites and permissions.");
            return text;
        }
    }
    static void Parse(string[] args) {
        mode=Path.GetFileName(source).Contains("-Uninstall-")?"uninstall":"install";
        foreach (var raw in args) {
            var pair=raw.TrimStart('/').Split(new char[]{'='},2);
            switch(pair[0].ToLowerInvariant()){
            case "silent":silent=true; break;
            case "home":home=pair[1];break;
            case "dir":folder=pair[1];break;
            case "models":models=pair[1];break;
            case "endpoint":endpoint=pair[1];break;
            case "context":context=pair[1];break;
            case "rollback":mode="rollback";break;
            case "previous":mode="previous";break;
            case "repair":mode="repair";break;
            case "uninstall":mode="uninstall";break;
            case "restore":restore=true;flags.Add("restore");break;
            case "delete-accelerator-data":flags.Add("purge DELETE-ACCELERATOR-DATA");break;
            case "tray":case "traylogin":case "desktop":case "menu":case "login":case "auto":case "migrate":case "open":
                flags.Add(pair[0].ToLowerInvariant());break;
            default:throw new Exception("Unrecognised setup option.");
            }
        }
    }
    static void MainError(string text){
        File.WriteAllText(log,text);
        if(!silent) MessageBox.Show(text,NameText,MessageBoxButtons.OK,MessageBoxIcon.Error);
    }
    [STAThread] static int Main(string[] args) {
        source=Assembly.GetExecutingAssembly().Location;
        Application.EnableVisualStyles();
        try {
            Parse(args);
            if(Path.GetFileName(source)=="Maintenance.exe" || Path.GetFileName(source)=="Previous.exe"){
                // Hand off to a private copy so Windows can replace or remove the installed EXE.
                string temp=Path.Combine(Path.GetTempPath(),"cla-maint-"+Guid.NewGuid().ToString("N")+".exe");
                File.Copy(source,temp);
                var start=new ProcessStartInfo(temp,String.Join(" ",Array.ConvertAll(args,Quote)));
                start.UseShellExecute=false; start.EnvironmentVariables["CLA_TEMP_SETUP"]=temp;
                Process.Start(start);
                return 0;
            }
            stage=Extract();
            if(silent) {
                if(mode=="install") Execute("probe");
                Execute(mode); exitCode=0;
            } else Application.Run(new Wizard());
        } catch(Exception e){MainError(e.Message);}
        finally {
            if(stage!=null && Directory.Exists(stage)) try{Directory.Delete(stage,true);}catch(IOException){}
            if(python!=null && Environment.GetEnvironmentVariable("CLA_TEMP_SETUP")==source){
                string code="import os,sys,time;time.sleep(2);os.unlink(sys.argv[1])";
                var cleanup=new ProcessStartInfo(python,"-I -B -S -c "+Quote(code)+" "+Quote(source));
                cleanup.UseShellExecute=false;cleanup.CreateNoWindow=true;Process.Start(cleanup);
            }
        }
        return exitCode;
    }
    void Add(Control c,int x,int y,int w,int h){
        c.SetBounds(x,y,w,h); Controls.Add(c);
    }
    void Option(string key,string title,bool value){
        var box=new CheckBox{Text=title,Width=585,Height=22,Margin=new Padding(2),Checked=value||flags.Contains(key),Tag=key};
        choices.Controls.Add(box);
    }
    Wizard(){
        Text=NameText+"   /   "+VersionText; StartPosition=FormStartPosition.CenterScreen;
        AutoScaleMode=AutoScaleMode.Dpi; ClientSize=new Size(680,565);
        Font=new Font("Segoe UI",10); BackColor=Color.White; ForeColor=Color.FromArgb(25,49,48);
        FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
        Icon=Icon.ExtractAssociatedIcon(source);
        var banner=new Label{Text="    »   "+NameText+"     /     "+VersionText,Font=new Font("Segoe UI",16,FontStyle.Bold),
            ForeColor=Color.White,BackColor=Color.FromArgb(5,94,83),TextAlign=ContentAlignment.MiddleLeft};
        Add(banner,0,0,680,72);
        heading.Font=new Font("Segoe UI",15,FontStyle.Bold);
        Add(heading,32,93,618,37);Add(sub,34,136,612,55);
        details.TabStop=false;details.Multiline=true;details.ReadOnly=true;details.ScrollBars=ScrollBars.Vertical;
        details.BackColor=Color.FromArgb(244,248,247);details.BorderStyle=BorderStyle.FixedSingle;
        Add(details,34,194,610,270);
        choices.FlowDirection=FlowDirection.TopDown;choices.WrapContents=false;
        Add(choices,34,235,610,228);Add(location,34,195,610,32);
        location.Text=folder??"";Add(progress,34,478,610,5);
        var label=new Label{Text="statist1c   ·   Per-user installation",ForeColor=Color.DimGray};
        Add(label,34,514,290,30);
        Add(back,365,501,120,41);Add(next,496,501,148,41);
        next.BackColor=Color.FromArgb(6,115,98);next.ForeColor=Color.White;next.FlatStyle=FlatStyle.Flat;
        Shown+=(o,e)=>next.Focus();
        next.Click+=(o,e)=>Advance(); back.Click+=(o,e)=>{if(page>=1 && page<=3){page--;Draw();}else Close();};
        FormClosing+=(o,e)=>{if(running)e.Cancel=true;};
        if(mode=="install"){
            Option("migrate","Import existing bridge settings and switch to the plugin",false);
            Option("menu","Create Start menu launcher",true);
            Option("desktop","Create desktop shortcuts",false);
            Option("auto","Start Ollama on demand",false);
            Option("login","Start Ollama at Windows login",false);
            Option("tray","Launch the Windows tray when finished",false);
            Option("traylogin","Start the tray at Windows login",false);
            Option("open","Open the control panel when finished",true);
        } else if(mode=="uninstall") Option("purge DELETE-ACCELERATOR-DATA","Also delete settings, statistics, evidence cache and logs",false);
        Draw();
    }
    void Draw(){
        bool remove=mode=="uninstall";
        progress.Value=page*25;choices.Visible=page==2;location.Visible=page==2 && mode=="install";
        details.Visible=page!=2;back.Visible=page<4;back.Text=page==1||page==2?"Back":"Cancel";
        next.Text=page==0?(mode=="install"?"Accept license":"Continue"):page==1?"Options":page==2?((mode=="rollback"||mode=="previous")?"Roll back":remove?"Uninstall":mode=="repair"?"Repair":"Install"):"Finish";
        if(page==0){
            heading.Text=mode=="previous"?"Restore the previous release":mode=="rollback"?"Restore the former direct bridge":remove?"Remove Codex Local Accelerator":mode=="repair"?"Repair this installation":restore?"Restore the previous release":"Welcome to Setup";
            sub.Text=mode=="previous"?"Exit the tray and finish local work. Setup verifies the retained installer, preserves settings and restores its matching plugin and bridge.":mode=="rollback"?"Stop the managed server first. Setup checks the saved migration and refuses to overwrite subsequent configuration edits.":remove?"Owned components will be removed. Your projects, Codex credentials and Ollama models stay in place.":"Bridge and plugin will be maintained together. Finish current local tasks before continuing. Review the license below.";
            details.Text=File.ReadAllText(Path.Combine(stage,"LICENSE")).Replace("\r\n","\n").Replace("\n","\r\n");
        } else if(page==1){
            heading.Text="System check";sub.Text="Review local prerequisites. Setup does not install drivers or download model weights.";
        } else if(page==2){
            heading.Text=mode=="previous"?"Restore the previous release":mode=="rollback"?"Restore the former direct bridge":remove?"Choose what to keep":mode=="repair"?"Restore installed files":"Installation options";
            sub.Text=mode=="previous"?"Exit the tray and finish local work. Setup verifies the retained installer, preserves settings and restores its matching plugin and bridge.":mode=="rollback"?"Stop the managed server first. Setup checks the saved migration and refuses to overwrite subsequent configuration edits.":remove?"Stop the managed server first. Statistics are kept by default. Configuration backups remain for recovery.":mode=="repair"?"Restore owned files and revalidate the installed plugin. Project grants and statistics are preserved.":"Optional installation folder below. Leave blank for the current per-user location. Existing permissions are preserved.";
        } else if(page==3){
            string root=home??Environment.GetEnvironmentVariable("CODEX_HOME");
            if(String.IsNullOrEmpty(root)) root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),".codex");
            heading.Text="Permanently delete accelerator data?";
            sub.Text="Confirm to uninstall and delete the data below. Cancel to review your choices.";
            details.Text=Path.Combine(root,"ollama-bridge")+"\r\n\r\nSettings, project permissions, statistics, cached evidence and logs will be deleted. Project files, credentials and models stay in place.";
            next.Text="Confirm";
        } else if(page==4){
            heading.Text="Operation complete";sub.Text="Restart Codex after finishing current work to refresh available tools.";
        }
    }
    async void Advance(){
        if(running)return;
        if(showingError){showingError=false;Draw();return;}
        if(page==4){Close();return;}
        if(page==1){page=2;Draw();return;}
        bool probe=page==0;
        if(!probe){
            foreach(CheckBox c in choices.Controls) if(c.Checked)flags.Add((string)c.Tag);else flags.Remove((string)c.Tag);
            if(mode=="install" && location.Text.Trim()!="")folder=location.Text.Trim();
            if(page==2 && flags.Contains("purge DELETE-ACCELERATOR-DATA")){
                page=3;Draw();back.Focus();return;
            }
        }
        running=true;next.Enabled=back.Enabled=false;progress.Style=ProgressBarStyle.Marquee;
        heading.Text=probe?"Checking prerequisites…":"Applying changes…";
        try{
            string msg=await System.Threading.Tasks.Task.Run(()=>probe && mode!="install"?"Maintenance uses your existing Codex home. No model download required.":Execute(probe?"probe":mode));
            page=probe?1:4;details.Text=msg;if(!probe)exitCode=0;Draw();
        }catch(Exception e){
            showingError=true;page=probe?0:2;
            choices.Visible=location.Visible=back.Visible=false;
            heading.Text="Operation failed";sub.Text="Review the error below before trying again.";
            details.Text=e.Message;details.Visible=true;
            next.Text=probe?"Go back":"Options";
        }
        finally{running=false;next.Enabled=back.Enabled=true;progress.Style=ProgressBarStyle.Continuous;}
    }
}
