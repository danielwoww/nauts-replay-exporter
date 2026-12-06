// Read a few globals / pointer chains and check whether our hook bytes are in place.
const IMAGE_BASE = 0x400000;
const mod = Process.getModuleByName("Awesomenauts.exe");
const at = va => mod.base.add(va - IMAGE_BASE);
recv('peek', () => {
  const menus = at(0x10878e4).readPointer();
  const out = { menus: menus.toString() };
  if (!menus.isNull()) { out.browser = menus.add(0xec).readPointer().toString(); }
  out.frameHookBytes = Array.from(new Uint8Array(at(0x950fd0).readByteArray(5))).map(b => b.toString(16)).join(' ');
  out.hudHookBytes = Array.from(new Uint8Array(at(0x7e4fc0).readByteArray(5))).map(b => b.toString(16)).join(' ');
  let calls = 0;
  const l = Interceptor.attach(at(0x94fdf0), { onEnter() { calls++; } });
  Thread.sleep(1.0);
  l.detach();
  out.gameSingletonCallsPerSec = calls;
  send(out);
});
send({ ready: true });
