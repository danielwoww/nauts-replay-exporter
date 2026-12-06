"""Attach to the game, load a JS script, post one message, print the first reply, detach."""
import json, subprocess, sys, threading, frida

script_path, msg_type, payload = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
out = subprocess.run(["tasklist", "/fi", "imagename eq Awesomenauts.exe", "/fo", "table", "/nh"],
                     capture_output=True, text=True).stdout
pid = int([l.split()[1] for l in out.splitlines() if l.lower().startswith("awesomenauts")][0])
session = frida.attach(pid)
script = session.create_script(open(script_path, encoding="utf-8").read())
done = threading.Event()

def on_message(msg, data):
    p = msg.get("payload", msg)
    if isinstance(p, dict) and p.get("ready"):
        script.post({"type": msg_type, **payload})
        return
    print(json.dumps(p, indent=1))
    done.set()

script.on("message", on_message)
script.load()
done.wait(float(sys.argv[4]) if len(sys.argv) > 4 else 300)
session.detach()
