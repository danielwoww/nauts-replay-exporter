const mod = Process.getModuleByName("Awesomenauts.exe");
const at = va => mod.base.add(va - 0x400000);
const rva = p => p.sub(mod.base).toInt32() + 0x400000;
let patched = 0;
Interceptor.attach(at(0xb3e820), {
  onEnter(args) {
    const r = rva(this.returnAddress);
    if ((r > 0x7cced0 && r < 0x7cd210) || (r > 0x7cd300 && r < 0x7cdc30)) {
      if (args[0].toInt32() === 64) { args[0] = ptr(30); this.p = 1; patched++; if (patched < 20 || patched % 500 == 0) send({t:'w', r:r.toString(16), n:patched}); }
    }
  },
  onLeave(ret) { if (this.p && patched < 20) send({t:'val', lo: ret.toInt32()}); }
});
// hash capture
let n = 0;
function stdbytes(p){ const len=p.add(16).readU32(), cap=p.add(20).readU32(); const b= cap<16?p:p.readPointer(); return b.readByteArray(len); }
Interceptor.attach(at(0x806f10), {
  onEnter(args) {
    if (n >= 4) return;
    this.k = n++;
    this.out = this.context.ecx;
    send({t:'hin', k:this.k, lo:this.context.esp.add(4).readU32(), hi:this.context.esp.add(8).readU32()}, stdbytes(this.context.edx));
  },
  onLeave() { if (this.out) send({t:'hout', k:this.k}, stdbytes(this.out)); }
});
Interceptor.attach(at(0x83fee0), {
  onEnter() {
    const r = rva(this.returnAddress);
    if (r < 0x806f10 || r > 0x807000 || n > 4) return;
    const p = this.context.ecx, len = this.context.edx.toInt32();
    send({t:'sha', len:len}, (len > 0 && len < 100000) ? p.readByteArray(len) : null);
  }
});
send({t:'ready'});
