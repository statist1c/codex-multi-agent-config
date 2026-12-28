"""On-demand inventory. No driver changes, AI dependencies or background polling."""
import ctypes as c
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import uuid


def adapters():
    class Description(c.Structure):
        _fields_ = [("name", c.c_wchar*128),("ids", c.c_uint32*4),("memory", c.c_size_t*3),
                    ("luid", c.c_uint32*2),("flags", c.c_uint32)]

    def invoke(ptr, slot, *args):
        table = c.cast(ptr,c.POINTER(c.POINTER(c.c_void_p))).contents
        method = c.WINFUNCTYPE(c.c_long,c.c_void_p,*[type(x) for x in args])(table[slot])
        return method(ptr,*args)

    factory = c.c_void_p()
    iid = c.create_string_buffer(uuid.UUID("770AAE78-F26F-4DBA-A829-253C83D1B387").bytes_le)
    if c.windll.dxgi.CreateDXGIFactory1(iid,c.byref(factory)) != 0:
        return {}
    mapping = {}
    try:
        for index in range(32):
            adapter = c.c_void_p()
            if invoke(factory,12,c.c_uint32(index),c.pointer(adapter)) != 0:
                break
            try:
                desc = Description()
                if invoke(adapter,10,c.pointer(desc)) == 0 and not desc.flags & 2:
                    mapping["luid_0x%08x_0x%08x"%(desc.luid[1],desc.luid[0])] = desc.name
            finally:
                invoke(adapter,2)
    finally:
        invoke(factory,2)
    return mapping


def attach(mapping, readings):
    results=[]
    for luid, name in mapping.items():
        counters={}
        for sample in readings.get("engine") or []:
            key=sample["Name"].lower().partition(luid)[2]
            if key and sample["UtilizationPercentage"] is not None:
                counters[key]=counters.get(key,0)+sample["UtilizationPercentage"]
        data={"device":name}
        for engine in ("3d","compute","cuda"):
            values=[n for k,n in counters.items() if "_engtype_"+engine in k]
            if values:
                data[engine+"_percent"]=min(100,max(values))
        for sample in readings.get("memory") or []:
            if sample["Name"].lower().startswith(luid+"_"):
                for key in ("SharedUsage","DedicatedUsage"):
                    if sample.get(key) is not None:
                        data[key+"_MiB"]=round(sample[key]/1048576,1)
        results.append(data)
    return results


def inventory():
    info={"cpu":None,"devices":[], "experimental_inference":"Disabled",
          "semantic_index":"Disabled", "npu_usage":None}
    if os.name!="nt":
        cpu=Path("/proc/cpuinfo")
        if cpu.is_file():
            info["cpu"]=next((s.partition(":")[2].strip() for s in cpu.read_text().splitlines()
                              if s.startswith("model name")),info["cpu"])
        return info
    shell=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    code=r"""
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$c=Get-CimInstance Win32_Processor | Select-Object -First 1
@{cpu=$c.Name; cpu_percent=$c.LoadPercentage
  devices=@(Get-CimInstance Win32_PnPEntity -Filter "PNPClass='Display' OR PNPClass='ComputeAccelerator'" |
    ForEach-Object {
      $driver=Get-ItemPropertyValue -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Enum\'+$_.DeviceID) -Name Driver -ErrorAction SilentlyContinue
      $version=if($driver){Get-ItemPropertyValue -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Control\Class\'+$driver) -Name DriverVersion -ErrorAction SilentlyContinue}
      [pscustomobject]@{DeviceName=$_.Name;DriverVersion=$version}
    })
  memory=@(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory |
    Select-Object Name,SharedUsage,DedicatedUsage)
  engine=@(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine |
    Select-Object Name,UtilizationPercentage)
} | ConvertTo-Json -Compress -Depth 4
"""
    data=json.loads(subprocess.check_output([str(shell),"-NoProfile","-NonInteractive","-Command",code],
        timeout=27, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW).decode("utf-8-sig"))
    info["engines"]=attach(adapters(),data)
    info.update({k:data.get(k) for k in ("cpu","cpu_percent","devices")})
    return info


def report():
    from runtime import HIDDEN, executable
    from local import hardware
    info=hardware()
    try:
        info.update(json.loads(subprocess.check_output([sys.executable,"-I","-B","-S",str(Path(__file__).resolve())],
                    stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=32,creationflags=HIDDEN)))
    except (ValueError,OSError,subprocess.SubprocessError):
        info["inventory"]="Device counters unavailable"
    if executable("nvidia-smi"):
        try:
            rows=subprocess.check_output([executable("nvidia-smi"),
                "--query-gpu=name,driver_version,power.draw,temperature.gpu","--format=csv,noheader,nounits"],
                timeout=5,creationflags=HIDDEN,stderr=subprocess.DEVNULL,text=True)
            for row in rows.splitlines():
                name,driver,power,temp=row.split(", ")
                if name==info.get("gpu"):
                    info["nvidia_driver"]=driver
                    for key,value in (("watts",power),("temperature_C",temp)):
                        if re.fullmatch(r"\d+(\.\d+)?",value):
                            info[key]=float(value)
        except (ValueError,OSError,subprocess.SubprocessError):
            pass
    return info


if __name__=="__main__":
    print(json.dumps(inventory()))
