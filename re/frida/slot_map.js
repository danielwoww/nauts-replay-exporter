// Log hotkey slot -> index into the replay's player vector (widget+0x3c), and vector size.
const IMAGE_BASE = 0x400000;
const mod = Process.getModuleByName("Awesomenauts.exe");
const at = va => mod.base.add(va - IMAGE_BASE);
Interceptor.attach(at(0x80d7f0), {
  onEnter(args) {
    const tb = this.context.ecx, slot = this.context.esp.add(4).readU32();
    const widget = tb.add(100).readPointer().add(slot * 4).readPointer();
    const idx = widget.add(0x3c).readU32();
    const data = tb.add(8).readPointer();
    const vb = data.add(0x74).readPointer(), ve = data.add(0x78).readPointer();
    send({ slot, vectorIndex: idx, players: ve.sub(vb).toInt32() / 4, player: vb.add(idx * 4).readPointer().toString(),
           dataObj: data.toString(), toolbar: tb.toString() });
  }
});
send({ ready: true });
