// Runs build 423's own .b chunk parser (0x7cced0) on build-412 chunk files inside a game instance,
// with the player-id width (ReplayFormatSettings+0x38, 64 bits in 423, 30 bits in 412) forced to
// 30 bits, and records the bit position of every id field.  Only patches memory of this instance.
const mod = Process.getModuleByName("Awesomenauts.exe");
const at = va => mod.base.add(va - 0x400000);
const parseChunk = new NativeFunction(at(0x7cced0), 'pointer', ['pointer', 'int'], 'thiscall');
// code cave: log stream bit position, force width 30, jump to the 64-bit reader 0xb3e820
const MAXLOG = 4096;
const logBuf = Memory.alloc(4 * (MAXLOG + 2));     // [0] = count, [1..] = positions
const cave = Memory.alloc(Process.pageSize);
let widthOverride = 30;
function u32le(v) { return [v & 255, (v >>> 8) & 255, (v >>> 16) & 255, (v >>> 24) & 255]; }
{
  const lb = logBuf.toUInt32();
  const pre = [0x53, 0xBB, ...u32le(lb), 0x8B, 0x03, 0x3D, ...u32le(MAXLOG), 0x73, 0x09,
               0x8B, 0x51, 0x08, 0x89, 0x54, 0x83, 0x04, 0xFF, 0x03, 0x5B,
               0xC7, 0x44, 0x24, 0x04, ...u32le(widthOverride)];
  const jmpAt = cave.add(pre.length);
  const rel = at(0xb3e820).sub(jmpAt.add(5)).toInt32();
  const bytes = pre.concat([0xE9, ...u32le(rel >>> 0)]);
  Memory.protect(cave, Process.pageSize, 'rwx');
  cave.writeByteArray(bytes);
}
const widthImm = cave.add(29);   // imm32 of 'mov dword [esp+4], <width>'
function setWidth(wd) { widthImm.writeU32(wd); }
for (const site of [0x7ccfa9, 0x7cd432]) {
  Memory.patchCode(at(site), 5, code => { const w = new X86Writer(code, { pc: at(site) }); w.putCallAddress(cave); w.flush(); });
}
let results = [];
function runOne(item) {
  const bytes = new Uint8Array(item.data.length / 2);
  for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(item.data.substr(i * 2, 2), 16);
  const buf = Memory.alloc(bytes.length + 64);
  buf.writeByteArray(bytes.buffer);
  const ctx = Memory.alloc(0x40);
  const w = [0, 0, 1, 0, 0, bytes.length * 8, 0, bytes.length, 0x20, 0];
  for (let i = 0; i < w.length; i++) ctx.add(i * 4).writeU32(w[i]);
  ctx.add(24).writePointer(buf);
  logBuf.writeU32(0);
  let err = null;
  try { parseChunk(ctx, item.version); } catch (e) { err = '' + e; }
  const n = logBuf.readU32(), pos = [];
  for (let i = 0; i < n; i++) pos.push(logBuf.add(4 + 4 * i).readU32());
  return { key: item.key, pos: pos, end: ctx.add(12).readU32(), ver: ctx.add(32).readU32(), size: bytes.length, err: err };
}
let done = false;
Interceptor.attach(at(0x94fe80), {  // game-thread per-frame update: do the work on the game thread
  onEnter() {
    while (!done) {
      let msg = null;
      recv('op', m => { msg = m; }).wait();
      if (msg.done) { done = true; break; }
      if (msg.width) setWidth(msg.width);
      const out = [];
      for (const it of msg.items) out.push(runOne(it));
      send({ t: 'res', res: out });
    }
  }
});
send({ t: 'ready' });
