import ctypes, sys, time, winreg, threading, subprocess, os
from ctypes import wintypes
from pathlib import Path
dll=Path("sidestep/backends/camera/sidestep-camera.dll").resolve()
if len(sys.argv)>1:
    import cv2, numpy
    from pygrabber.dshow_graph import FilterGraph
    out=open(sys.argv[1],"w")
    try:
        names=FilterGraph().get_input_devices(); print("devices",names,file=out)
        c=cv2.VideoCapture(names.index("Sidestep Camera"),cv2.CAP_DSHOW)
        print("open",c.isOpened(),file=out)
        t=time.time(); n=0
        while time.time()-t<3:
            ok,f=c.read(); n+=ok
        print("frames",n,None if f is None else (f.shape,f[100,100].tolist(),f[600,1000].tolist()),file=out)
    except BaseException as e: print(repr(e),file=out)
    out.close(); sys.exit()
adv=ctypes.WinDLL("advapi32")
lib=ctypes.CDLL(str(dll))
HKCR=wintypes.HKEY(0x80000000)
adv.RegOverridePredefKey.argtypes=[wintypes.HKEY,wintypes.HKEY]
with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r"Software\Classes") as k:
    print("override",adv.RegOverridePredefKey(HKCR,wintypes.HKEY(int(k))))
    print("register",hex(lib.DllRegisterServer()&0xffffffff))
    print("back",adv.RegOverridePredefKey(HKCR,None))
def dump(root,path,d=0):
    try: k=winreg.OpenKey(root,path)
    except OSError as e: print("  "*d,path,"-",e); return
    for i in range(winreg.QueryInfoKey(k)[1]):
        n,v,t=winreg.EnumValue(k,i); print("  "*d,path[-45:],n,str(v)[:90])
    for i in range(winreg.QueryInfoKey(k)[0]): dump(root,path+"\\"+winreg.EnumKey(k,i),d+1)
C="{5B1D2C7E-93A4-4E0B-8C56-2F7A61D0E9B3}"; V="{860BB310-5D01-11D0-BD3B-00A0C911CE86}"
for r,n in ((winreg.HKEY_CURRENT_USER,"HKCU"),(winreg.HKEY_LOCAL_MACHINE,"HKLM")):
    print(n); dump(r,"Software\\Classes\\CLSID\\"+C); dump(r,"Software\\Classes\\CLSID\\"+V+"\\Instance\\"+C)
lib.scCreateCamera.restype=ctypes.c_void_p; lib.scCreateCamera.argtypes=[ctypes.c_int,ctypes.c_int,ctypes.c_float]
lib.scSendFrame.argtypes=[ctypes.c_void_p,ctypes.c_char_p]; lib.scIsConnected.argtypes=[ctypes.c_void_p]; lib.scIsConnected.restype=ctypes.c_bool
cam=lib.scCreateCamera(1280,720,30.0); print("camera",cam)
frame=bytes((10,120,230))*1280*720
seen=[]
def feed():
    while True:
        lib.scSendFrame(cam,frame); s=lib.scIsConnected(cam)
        if not seen or seen[-1]!=s: seen.append(s)
threading.Thread(target=feed,daemon=True).start()
me=str(Path(__file__).resolve()); tmp=Path(os.environ["TEMP"])
subprocess.run([sys.executable,me,str(tmp/"high.txt")],timeout=60); print("HIGH",(tmp/"high.txt").read_text())
(tmp/"go.cmd").write_text(f'@"{sys.executable}" "{me}" "{tmp/"medium.txt"}"\n')
print(subprocess.run(["runas","/trustlevel:0x20000",str(tmp/"go.cmd")],capture_output=True,text=True))
t=time.time()
while time.time()-t<30 and not (tmp/"medium.txt").exists(): time.sleep(.5)
time.sleep(12); print("MEDIUM",(tmp/"medium.txt").read_text() if (tmp/"medium.txt").exists() else None)
page=tmp/"page.html"
print("connected",seen)
os._exit(0)
