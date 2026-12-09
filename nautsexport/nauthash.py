"""(copy of re/replay412/nauthash.py, used by splits.py) Awesomenauts replay summary hash (reverse engineered from build 423: 0x804af0 -> 0x806f10).
hash = hex( permute( SHA1( printed_xml + str(profileIdentifier) ), seed=20*profileIdentifier ) )
printed_xml = the <Replay> element printed by TinyXML (4-space indent, LF), without the <Hash> child
and without a 'filename' attribute; non-ASCII bytes (Latin-1 on disk) are printed as UTF-8."""
import hashlib,re
def perm(n,pid):
    seed=(n*pid)&0xFFFFFFFFFFFFFFFF
    w=seed&0xffffffff; z=seed>>32
    if z==0: z=1
    if w==0: w=0xffffffff
    lst=list(range(n)); out=[]
    while lst:
        z=((z>>16)+(z&0xffff)*36969)&0xffffffff
        if z==0: z=1
        w=((w>>16)+(w&0xffff)*18000)&0xffffffff
        if w==0: w=0xffffffff
        r=((z<<16)+w)&0xffffffff
        out.append(lst.pop(r%len(lst)))
    return out
def summary_hash(printed:bytes,pid:int)->str:
    d=hashlib.sha1(printed+str(pid).encode()).digest()
    return bytes(d[i] for i in perm(len(d),pid)).hex()
def printed_from_file(raw:bytes)->bytes:
    """Approximate the printer output from a per-replay Replays.info file (CRLF, Latin-1)."""
    t=raw.replace(b'\r\n',b'\n')
    t=re.sub(rb'[ \t]*<Hash [^>]*/>\n',b'',t)
    t=re.sub(rb' filename="[^"]*"',b'',t)
    t=re.sub(rb'^<\?xml[^>]*\?>\n',b'',t)
    return t.decode('latin-1').encode('utf-8')
def check_file(raw:bytes):
    m=re.search(rb'<Hash profileIdentifier="(\d+)" hash="([0-9a-f]+)" />',raw)
    if not m: return None
    pid=int(m.group(1)); return summary_hash(printed_from_file(raw),pid)==m.group(2).decode()
def rehash(raw:bytes)->bytes:
    m=re.search(rb'<Hash profileIdentifier="(\d+)" hash="([0-9a-f]+)" />',raw)
    pid=int(m.group(1)); h=summary_hash(printed_from_file(raw),pid).encode()
    return raw[:m.start(2)]+h+raw[m.end(2):]
