"""Opt-in, per-user Windows shortcuts. Never replace someone else's link."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys

from runtime import HIDDEN, WINDOWS, lease
from storage import encode, digest, read, replace

DESKTOP = {"Start Local AI": "start", "Stop Local AI": "stop", "Restart Local AI": "restart",
           "Free GPU Memory": "free", "Local AI Status": "panel"}


def links(login, maintenance=False):
    path = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 2 if login == "menu" else 7 if login else 16, None, 0, path):
        raise ValueError("Windows user folder unavailable")
    items = {"Codex Local Accelerator": "panel"} if login == "menu" else {"Codex Local Accelerator": "auto"} if login else DESKTOP
    if login=="tray":
        items={"Local Accelerator Tray":"tray"}
    if login == "menu":
        items.update({k:v for k,v in DESKTOP.items() if v != "panel"})
        items["Accelerator Diagnostics"] = "diagnostics"
        if maintenance:
            items.update({"Repair Accelerator":"repair", "Uninstall Accelerator":"uninstall"})
    return {Path(path.value) / (name+".lnk"): action for name, action in items.items()}


def update(state, login, enable, base=None, check=False):
    if not WINDOWS or type(enable) is not bool:
        raise ValueError("Windows only")
    marker = state / ("tray.json" if login=="tray" else "menu.json" if login == "menu" else "login.json" if login else "shortcuts.json")
    with lease(state / "links.lock"):
        hashes = json.loads(read(marker) or b"{}")
        if not enable and not marker.exists():
            raise ValueError("No matching shortcut ownership record")
        items = links(login, base is not None)
        for path in items:
            if not enable and path.name not in hashes:
                continue
            if path.exists() and digest(read(path)) != hashes.get(path.name):
                raise ValueError("Unmanaged or changed shortcut. Review " + path.name)
        if check:
            return
        for path, action in items.items():
            if not enable and path.name not in hashes:
                continue
            if path.exists():
                if digest(read(path)) != hashes.get(path.name):
                    raise ValueError("Unmanaged or changed shortcut. Review " + path.name)
                if enable:
                    continue
                path.unlink()
            if enable:
                shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
                target = Path(sys.executable).with_name("pythonw.exe")
                if not target.is_file():
                    raise ValueError("Install Python with pythonw.exe")
                args = subprocess.list2cmdline(["-I", "-B", "-S", str(state / "panel.py"),
                                               action, str(state)])
                icon = base / "Maintenance.exe" if base else state / "accelerator.ico"
                if action in ("repair","uninstall"):
                    target = icon
                    args = subprocess.list2cmdline(["/"+action,"/home="+str(state.parent)])
                script = ("$ErrorActionPreference='Stop';"
                          "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK_FILE);"
                          "$s.TargetPath=$env:LINK_PYTHON;$s.Arguments=$env:LINK_ARGS;$s.IconLocation=$env:LINK_ICON;$s.Save()")
                subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", script],
                               env=dict(os.environ, LINK_FILE=str(path), LINK_PYTHON=str(target), LINK_ARGS=args, LINK_ICON=str(icon)+",0"),
                               check=True, timeout=12, creationflags=HIDDEN, stdout=subprocess.DEVNULL)
                hashes[path.name] = digest(read(path))
                replace(marker, encode(hashes))
        if not enable:
            replace(marker, None)
    return "Windows shortcuts updated"

# Fixed menu actions, no shell interpolation of paths, model text or configuration.
TRAY = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$icon=New-Object System.Windows.Forms.NotifyIcon
$images=@{}
$size=[Windows.Forms.SystemInformation]::SmallIconSize
foreach($name in 'accelerator','idle','active','paused','offline','error','update'){
    $file=Join-Path $env:CLA_STATE ($name+'.ico')
    $images[$name]=[Drawing.Icon]::new($file,$size)
}
$icon.Icon=$images['accelerator']
$menu=New-Object System.Windows.Forms.ContextMenuStrip
$icon.ContextMenuStrip=$menu
function Invoke-Accelerator([string]$op) {
    if($op -eq 'exit'){[Windows.Forms.Application]::ExitThread();return}
    if($script:operation -and $op -ne 'panel'){return}
    $start=New-Object Diagnostics.ProcessStartInfo
    $start.FileName=$env:CLA_PYTHONW
    $start.Arguments='-I -B -S "'+$env:CLA_PANEL+'" '+$op+' "'+$env:CLA_STATE+'"'
    $start.UseShellExecute=$false
    $start.CreateNoWindow=$true
    if($op -eq 'panel'){[void][Diagnostics.Process]::Start($start);return}
    $start.FileName=$env:CLA_PYTHON
    $start.RedirectStandardOutput=$true
    $start.RedirectStandardError=$true
    $start.EnvironmentVariables['CLA_TRAY_OUTPUT']='1'
    try{
        $script:operation=[Diagnostics.Process]::Start($start)
        $script:output=$script:operation.StandardOutput.ReadToEndAsync()
        $script:errors=$script:operation.StandardError.ReadToEndAsync()
        $notice.Text='Working...'
    }catch{$notice.Text='Unable to start action. Open the dashboard for diagnostics.'}
}
function Add-Action([string]$caption,[string]$op){
    $item=$menu.Items.Add($caption)
    if($op -in 'stop','restart','free','game','disable'){
        $scope=$item.DropDownItems.Add('Local Accelerator | '+$env:CLA_STATE.Replace('&','&&'))
        $scope.Enabled=$false
        [void]$item.DropDownItems.Add('Cancel')
        $item=$item.DropDownItems.Add('Confirm - '+$caption)
    }
    $item.Tag=$op
    $item.add_Click({Invoke-Accelerator $this.Tag})
}
function Update-Indicator {
    if(!(Test-Path -LiteralPath $env:CLA_PANEL) -or (Test-Path -LiteralPath ($env:CLA_STATE+'\exit-tray'))){
        [Windows.Forms.Application]::ExitThread()
        return
    }
    if($script:operation -and $script:operation.HasExited){
        $text=if($script:operation.ExitCode){$script:errors.Result}else{$script:output.Result}
        $text=($text -replace '\s+',' ').Trim().Replace('&','&&')
        $notice.Text=$text.Substring(0,[Math]::Min(88,$text.Length))
        $notice.ToolTipText=$text
        $script:operation.Dispose()
        $script:operation=$null
    }
    try{
        $line= & $env:CLA_PYTHON -I -B -S $env:CLA_PANEL indicator $env:CLA_STATE
        if(!$line){throw 'Unavailable'}
        $key=switch -Regex ($line){
            '^Disabled|^Offline' {'offline'; break}
            '^Paused' {'paused'; break}
            '^Active' {'active'; break}
            'Update available' {'update'; break}
            '^Online|^Model loaded' {'idle'; break}
            default {'error'}
        }
        if($icon.Icon -ne $images[$key]){$icon.Icon=$images[$key]}
        $icon.Text='Accelerator | '+$line
        $status.Text=$line
    }catch{$icon.Icon=$images['error'];$icon.Text='Accelerator | Error';$status.Text='Error'}
}
$status=$menu.Items.Add('Starting')
$status.Enabled=$false
$notice=$menu.Items.Add('Action results appear here')
$notice.Enabled=$false
Add-Action 'Open Local Accelerator' panel
Add-Action 'Server and task status' indicator
Add-Action 'Enable acceleration' enable
Add-Action 'Disable acceleration' disable
Add-Action 'Pause inference' pause
Add-Action 'Resume inference' resume
Add-Action 'Start Ollama' start
Add-Action 'Stop Ollama' stop
Add-Action 'Restart Ollama' restart
Add-Action 'Free GPU memory' free
Add-Action 'Gaming mode' game
Add-Action 'Restore previous profile' restore
Add-Action 'Check for updates' check
Add-Action 'Diagnostics' diagnostics
Add-Action 'Exit tray' exit
$icon.add_DoubleClick({Invoke-Accelerator panel})
$timer=New-Object Windows.Forms.Timer
$timer.Interval=5000
$timer.add_Tick({Update-Indicator})
try{
    $icon.Visible=$true
    Update-Indicator
    $timer.Start()
    [Windows.Forms.Application]::Run()
}finally{
    $timer.Dispose()
    $icon.Visible=$false
    $menu.Dispose()
    $icon.Dispose()
    foreach($image in $images.Values){$image.Dispose()}
}
"""


def running(state):
    if not WINDOWS:
        return False
    try:
        with lease(state/"tray.lock"):
            return False
    except BlockingIOError:
        return True


def tray(state,background=False):
    if not WINDOWS:
        raise ValueError("Windows only")
    if running(state):
        return "Tray already running"
    shell=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    python=Path(sys.executable).with_name("python.exe")
    windowless=python.with_name("pythonw.exe")
    if not windowless.is_file():
        raise ValueError("Install Python with pythonw.exe")
    if background:
        import time
        proc=subprocess.Popen([str(windowless),"-I","-B","-S",str(state/"panel.py"),"tray",str(state)],
                              stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              cwd=state,creationflags=HIDDEN)
        for _ in range(40):
            time.sleep(.1)
            if running(state):
                return "Starting tray"
            if proc.poll() is not None:
                break
        raise ValueError("Tray startup unavailable")
    with lease(state/"tray.lock"):
        (state/"exit-tray").unlink(missing_ok=True)
        env=dict(os.environ,CLA_PYTHON=str(python),CLA_PYTHONW=str(windowless),
                 CLA_PANEL=str(state/"panel.py"),CLA_STATE=str(state))
        subprocess.run([str(shell),"-NoProfile","-NonInteractive","-STA","-WindowStyle","Hidden",
                        "-Command",TRAY],env=env,cwd=state,stdin=subprocess.DEVNULL,
                       creationflags=HIDDEN,check=True)
        (state/"exit-tray").unlink(missing_ok=True)
