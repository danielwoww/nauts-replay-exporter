"""Start an exporter run, attach frida to the NEW Awesomenauts.exe it launches, save messages+data."""
import frida, subprocess, sys, time, json, os
script, outdir, clips, expout = sys.argv[1:5]; clips=os.path.abspath(clips)
os.makedirs(outdir, exist_ok=True)
def pids():
    o=subprocess.run(["tasklist","/fi","imagename eq Awesomenauts.exe","/fo","csv","/nh"],capture_output=True,text=True).stdout
    return {int(l.split('","')[1]) for l in o.splitlines() if l.startswith('"Awesomenauts')}
before=pids()
proc=subprocess.Popen([sys.executable,"-m","nautsexport","export",clips,"-o",expout,"--convert","none","--resolution","640x360"],cwd=r"C:\dev\nauts-replay-exporter")
pid=None
for _ in range(600):
    new=pids()-before
    if new: pid=new.pop(); break
    time.sleep(0.1)
print("game pid",pid,flush=True)
time.sleep(0.5)
s=frida.attach(pid); sc=s.create_script(open(script).read())
log=open(os.path.join(outdir,"msgs.jsonl"),"a")
cnt=[0]
def on(msg,data):
    p=msg.get('payload',msg); 
    if data is not None:
        fn=os.path.join(outdir,f"d{cnt[0]:03d}.bin"); cnt[0]+=1; open(fn,'wb').write(data); p['file']=fn
    log.write(json.dumps(p)+"\n"); log.flush(); print(p,flush=True)
sc.on('message',on); sc.load()
proc.wait()
print("exporter exit",proc.returncode)
