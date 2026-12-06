"""Attach Frida to the running game, load a JS hook script, print messages until Ctrl+C / timeout."""
import json, sys, time, frida

script_path = sys.argv[1]
seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 600
log = open(sys.argv[3], "a", encoding="utf-8") if len(sys.argv) > 3 else None

import subprocess
pid = int([l.split()[1] for l in subprocess.run(["tasklist","/fi","imagename eq Awesomenauts.exe","/fo","table","/nh"],capture_output=True,text=True).stdout.splitlines() if l.lower().startswith("awesomenauts")][0])
session = frida.attach(pid)
script = session.create_script(open(script_path, encoding="utf-8").read())

def on_message(msg, data):
    line = json.dumps(msg.get("payload", msg))
    print(line, flush=True)
    if log:
        log.write(line + "\n"); log.flush()

script.on("message", on_message)
script.load()
end = time.time() + seconds
try:
    while time.time() < end:
        time.sleep(0.5)
finally:
    session.detach()
