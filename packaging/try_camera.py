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
HKCR=wintypes.HKEY(0xFFFFFFFF80000000)
adv.RegOverridePredefKey.argtypes=[wintypes.HKEY,wintypes.HKEY]
with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r"Software\Classes") as k:
    print("override",adv.RegOverridePredefKey(HKCR,wintypes.HKEY(int(k))))
    print("register",hex(lib.DllRegisterServer()&0xffffffff))
    print("back",adv.RegOverridePredefKey(HKCR,None))
def dump(root,path,d=0):
    try: k=winreg.OpenKey(root,path)
    except OSError as e: print("  "*d,path,"-",e); return
    for i in range(winreg.QueryInfoKey(k)[1]):
        n,v,t=winreg.EnumValue(k,i); print("  "*d,path[-45:],n,(v.hex() if isinstance(v,bytes) else str(v)[:90]))
    for i in range(winreg.QueryInfoKey(k)[0]): dump(root,path+"\\"+winreg.EnumKey(k,i),d+1)
C="{5B1D2C7E-93A4-4E0B-8C56-2F7A61D0E9B3}"; V="{860BB310-5D01-11D0-BD3B-00A0C911CE86}"
for r,n in ((winreg.HKEY_CURRENT_USER,"HKCU"),(winreg.HKEY_LOCAL_MACHINE,"HKLM")):
    print(n); dump(r,"Software\\Classes\\CLSID\\"+C); dump(r,"Software\\Classes\\CLSID\\"+V+"\\Instance\\Sidestep Camera")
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

import http.server
answers=[]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type","text/html"); self.end_headers()
        self.wfile.write(b"""<video id=v muted autoplay></video><script>(async()=>{let r=[];try{
        await (await navigator.mediaDevices.getUserMedia({video:true})).getTracks().forEach(t=>t.stop());
        const d=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind=='videoinput');r.push(d.map(d=>d.label));
        const s=await navigator.mediaDevices.getUserMedia({video:{deviceId:d.find(x=>x.label.includes('Sidestep')).deviceId,width:1280,height:720}});
        v.srcObject=s;await v.play();let n=0;const t=performance.now();const f=()=>{n++;v.requestVideoFrameCallback(f)};v.requestVideoFrameCallback(f);
        await new Promise(r=>setTimeout(r,3000));const c=document.createElement('canvas');c.width=v.videoWidth;c.height=v.videoHeight;const x=c.getContext('2d');x.drawImage(v,0,0);
        r.push([c.width,c.height,n,[...x.getImageData(100,100,1,1).data]]);}catch(e){r.push(String(e))}
        await fetch('/done',{method:'POST',body:JSON.stringify(r)})})()</script>""")
    def do_POST(self):
        answers.append(self.rfile.read(int(self.headers["Content-Length"])).decode()); self.send_response(200); self.end_headers()
web=http.server.ThreadingHTTPServer(("127.0.0.1",8123),H); threading.Thread(target=web.serve_forever,daemon=True).start()
chrome=r"C:\Program Files\Google\Chrome\Application\chrome.exe"
def ask(name,start):
    n=len(answers); start(); t=time.time()
    while time.time()-t<30 and len(answers)==n: time.sleep(.3)
    print(name,answers[n:])
flags="--headless=new --no-first-run --use-fake-ui-for-media-stream --user-data-dir="
ask("CHROME high",lambda: subprocess.Popen(f'"{chrome}" {flags}"{tmp}\\c1" http://127.0.0.1:8123/'))
(tmp/"go2.cmd").write_text(f'@"{chrome}" {flags}"{tmp}\\c2" http://127.0.0.1:8123/\n')
ask("CHROME medium",lambda: subprocess.run(["runas","/trustlevel:0x20000",str(tmp/"go2.cmd")]))
print("connected",seen)
os._exit(0)
