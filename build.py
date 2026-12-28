"""Build official distributions from tracked sources. No model or credential packaging."""
from pathlib import Path
import gzip
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import zlib

import sync

ROOT = sync.ROOT
VERSION = json.loads((ROOT/"bridge/version.json").read_bytes())["product"]
PREFIX = "CodexLocalAccelerator-"


def icon():
    # 32-bit Windows DIB. The same double-chevron as the plugin artwork.
    data = bytearray()
    for y in reversed(range(64)):
        for x in range(64):
            mark = any(abs(x-start+(abs(y-32))) < 4 and abs(y-32) <= 16 for start in (27,45))
            alpha = 255 if max(13-x,x-50,0)**2 + max(13-y,y-50,0)**2 < 169 else 0
            data.extend((255,255,255,alpha) if mark else (104,121,8,alpha))
    body = struct.pack("<IIIHHIIIIII",40,64,128,1,32,0,len(data),0,0,0,0)+data+bytes(512)
    return struct.pack("<HHHBBBBHHII",0,1,1,64,64,0,0,1,32,len(body),22)+body


def inputs():
    names = subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode().split("\0")
    selected = {}
    forbidden = re.compile(rb"(?i)C:[\\/]+Users[\\/]+Dev\b|D:[\\/]+Codex\b|github_pat_[\w]{32,}|gh[pousr]_[\w]{30,}|sk-[\w-]{30,}|-----BEGIN [ A-Z]*PRIVATE KEY|eyJ[\w-]{30,}\.")
    for name in filter(None,names):
        path = ROOT/name
        if path.is_symlink() or path.resolve()!=path:
            raise ValueError("Linked input "+name)
        data = path.read_bytes()
        if forbidden.search(data) or path.name in ("settings.json","auth.json","installed.json") or path.suffix in (
                ".sqlite3",".db",".log",".env",".exe",".key",".pem",".bin",".pyc"):
            raise ValueError("Review private or unexpected input "+name)
        if name.startswith(("plugins/", "bridge/", ".agents/", "agents/","docs/")) or (
                "/" not in name and (name in ("LICENSE","README.md","CHANGELOG.md")
                or path.suffix in (".ps1",".sh",".py",".pyw") or name.startswith("AGENTS"))):
            if name != "build.py":
                selected[name]=data
    return selected


def archive(path, files):
    with zipfile.ZipFile(path,"w") as out:
        for name,data in sorted(files.items()):
            info=zipfile.ZipInfo(name)
            info.external_attr=(0o100755 if name.endswith(".sh") else 0o100644)<<16
            out.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as check:
        assert check.testzip() is None and sorted(check.namelist()) == sorted(files)


def windows(out,files):
    with tempfile.TemporaryDirectory() as work:
        temp=Path(work)
        archive(temp/"payload.zip",{k:v for k,v in files.items() if not k.startswith("docs/")})
        (temp/"app.ico").write_bytes(icon())
        source=(ROOT/"installer/windows/Setup.cs").read_text(encoding="utf-8")
        (temp/"Setup.cs").write_text(source.replace("PRODUCT_VERSION", VERSION), encoding="utf-8-sig")
        exe=out/(PREFIX+"Setup-"+VERSION+"-x64.exe")
        compiler=Path(os.environ["SystemRoot"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        subprocess.run([str(compiler),"/nologo","/optimize+","/target:winexe","/platform:x64",
                        "/r:System.Windows.Forms.dll","/r:System.Drawing.dll","/r:System.IO.Compression.dll",
                        "/r:System.IO.Compression.FileSystem.dll","/win32icon:app.ico",
                        "/resource:payload.zip,payload.zip","/out:"+str(exe),"Setup.cs"],cwd=temp,check=True)
        other=out/(PREFIX+"Uninstall-"+VERSION+"-x64.exe")
        other.write_bytes(exe.read_bytes())
        return [exe,other]


def main(out):
    sync.sync()
    files=inputs()
    out.mkdir(parents=True,exist_ok=True)
    full=out/(PREFIX+"Portable-"+VERSION+".zip")
    archive(full,files)
    plugin=out/(PREFIX+"Plugin-"+VERSION+".zip")
    archive(plugin,{k:v for k,v in files.items() if k.startswith(("plugins/",".agents/")) or k in ("LICENSE","README.md")})
    linux=out/(PREFIX+"Linux-"+VERSION+".tar.gz")
    with linux.open("wb") as stream, gzip.GzipFile(fileobj=stream,mode="wb",mtime=0) as zipped:
        with tarfile.open(fileobj=zipped,mode="w") as tar:
            for name,data in sorted(files.items()):
                if name.endswith((".ps1",".pyw")):
                    continue
                info=tarfile.TarInfo(name)
                info.size=len(data)
                info.mode=0o755 if name.endswith(".sh") else 0o644
                tar.addfile(info,io.BytesIO(data))
    with tarfile.open(linux) as tar:
        assert tar.extractfile("bridge/version.json").read()==files["bridge/version.json"]
    assets=[full,plugin,linux]
    if os.name=="nt":
        assets.extend(windows(out,files))
    sums="".join(hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.name+"\n" for p in assets)
    (out/"SHA256SUMS.txt").write_text(sums,encoding="ascii",newline="\n")
    print(sums)


if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
