// Close-call extractor: runs the game's own replay block parser (0x7cced0) on .b chunk files inside a
// game instance whose game thread is held in the per-frame update (0x94fe80), and returns per-character
// record data (health, events, animations, effects, skill buttons) as compact JSON. Only reads memory.
const mod = Process.getModuleByName("Awesomenauts.exe");
const at = va => mod.base.add(va - 0x400000);
const parseChunk = new NativeFunction(at(0x7cced0), 'pointer', ['pointer', 'int'], 'thiscall');
function sstr(p) { try { const size = p.add(16).readU32(), cap = p.add(20).readU32(); if (size > 300) return null; return (cap >= 16 ? p.readPointer() : p).readUtf8String(size); } catch (e) { return null; } }
function vec(p) { const b = p.readPointer(), e = p.add(4).readPointer(); const n = e.sub(b).toInt32(); return [b, n > 0 && n < 0x400000 ? n : 0]; }
function track(p, stride, fn) { const [b, n] = vec(p); const out = []; for (let o = 0; o + stride <= n; o += stride) out.push(fn(b.add(o))); return out; }
const fi = q => [+q.readFloat().toFixed(4), q.add(4).readS32()];
function ptrs(p) { const [b, n] = vec(p); const out = []; for (let o = 0; o < n; o += 4) out.push(b.add(o).readPointer()); return out; }
function rec(r) {
  const ids = [r.add(0x1b4).readS32(), r.add(0x1b8).readS32(), r.add(0x1bc).readS32()];
  const o = { name: sstr(r.add(0x70)), cls: sstr(r.add(0xb8)), id: ids, t0: +r.add(0x10).readFloat().toFixed(4), t1: +r.add(0x20).readFloat().toFixed(4) };
  o.maxhp = track(r.add(0x2ec), 8, fi);
  o.hp = track(r.add(0x2fc), 8, fi);
  o.btn = [0xd8, 0xe8, 0xf8, 0x108].map(off => track(r.add(off), 8, fi));
  o.anim = track(r.add(0x324), 24, q => [+q.readFloat().toFixed(4), q.add(4).readS32(), +q.add(16).readFloat().toFixed(4)]);
  o.ev = ptrs(r.add(0x330)).map(e => [+e.add(0xc).readFloat().toFixed(4), e.add(0x14).readS32(), e.add(0x1c).readS32(), e.add(0x24).readS32(),
      [e.add(0x28).readS32(), e.add(0x2c).readS32(), e.add(0x30).readS32()], [e.add(0x34).readS32(), e.add(0x38).readS32(), e.add(0x3c).readS32()]]);
  o.fx = ptrs(r.add(0x33c)).map(e => [+e.add(0xc).readFloat().toFixed(4), +e.add(0x1c).readFloat().toFixed(4), e.add(0x20).readS32()]);
  return o;
}
function block(P) {
  const out = [];
  for (const ent of ptrs(P.add(0xa8))) for (const r of ptrs(ent.add(0x54))) {
    try {
      if (r.add(0x1b8).readS32() !== 1) continue;
      const name = sstr(r.add(0x70));
      if (!name) continue;                 // players only (creeps have no player name)
      out.push(rec(r));
    } catch (e) { out.push({ err: '' + e }); }
  }
  return out;
}
const keep = [];
let done = false;
Interceptor.attach(at(0x94fe80), {
  onEnter() {
    while (!done) {
      let msg = null;
      let bin = null;
      recv('op', (m, d) => { msg = m; bin = d; }).wait();
      if (msg.done) { done = true; send({ t: 'bye' }); break; }
      const res = [];
      for (const it of msg.items) {
        const r = { key: it.key };
        try {
          const bytes = new Uint8Array(bin, it.off, it.len);
          const buf = Memory.alloc(bytes.length + 64); buf.writeByteArray(bin.slice(it.off, it.off + it.len));
          const ctx = Memory.alloc(0x40);
          const w = [0, 0, 1, 0, 0, bytes.length * 8, 0, bytes.length, 0x20, 0];
          for (let i = 0; i < w.length; i++) ctx.add(i * 4).writeU32(w[i]);
          ctx.add(24).writePointer(buf);
          let P;
          try { P = parseChunk(ctx, it.version); } catch (e) { throw new Error('parse: ' + e); }
          if (P.isNull()) throw new Error('parse returned null');
          r.recs = block(P);
          r.consumed = ctx.add(12).readU32() + '/' + bytes.length * 8;
        } catch (e) { r.err = '' + e; }
        res.push(r);
      }
      send({ t: 'res', res });
    }
  }
});
send({ t: 'ready' });
