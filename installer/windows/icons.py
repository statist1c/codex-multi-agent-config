"""Rasterize the plugin's double chevron and terminal cursor into Win32 DIB groups."""
from pathlib import Path
import struct
import math

SIZES = (16,20,24,32,48,64,128,256)
COLORS = dict(accelerator=None,idle="46e884",active="439bff",paused="ffa340",
              offline="a9b5b4",error="ff514e",update="d293ff")


def pixel(x,y,badge):
    if badge:
        radius=(x-51)**2+(y-51)**2
        if radius<121:
            return badge
        if radius<169:
            return (255,255,255)
    if max(16-x,x-48,0)**2+max(16-y,y-48,0)**2>256:
        return None
    if 40<=x<=53 and abs(y-47)<=2.5:
        return (186,255,137)
    for start in (12,29):
        dx=x-start
        dy=14-abs(y-32)
        if dx+dy>=0 and abs(dx-dy)<=3*math.sqrt(2):
            return (255,255,255)
    return (8,121,104)


def bitmap(n,badge):
    scale=4 if n<=64 else 2
    data=bytearray()
    stride=((n+31)//32)*4
    mask=bytearray(n*stride)
    for row in range(n):
        for x in range(n):
            samples=[c for i in range(scale) for j in range(scale)
                     if (c:=pixel((x+(i+.5)/scale)*64/n,64-(row+(j+.5)/scale)*64/n,badge))]
            if samples:
                data.extend(round(sum(channel)/len(samples)) for channel in zip(*(s[::-1] for s in samples)))
                data.append(round(255*len(samples)/(scale*scale)))
            else:
                data.extend(bytes(4))
                mask[row*stride+x//8]|=128>>(x%8)
    return struct.pack("<IIIHHIIIIII",40,n,2*n,1,32,0,len(data),0,0,0,0)+data+mask


def group(color):
    frames=bytearray()
    header=bytearray(struct.pack("<HHH",0,1,len(SIZES)))
    for n in SIZES:
        frame=bitmap(n,bytes.fromhex(color) if color else None)
        header.extend(struct.pack("<BBBBHHII",n%256,n%256,0,0,1,32,len(frame),6+16*len(SIZES)+len(frames)))
        frames.extend(frame)
    return header+frames


if __name__=="__main__":
    for key,color in COLORS.items():
        (Path(__file__).resolve().parents[2]/"bridge"/(key+".ico")).write_bytes(group(color))
