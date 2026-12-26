#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prove the narrow fixed-white subtraction window equivalence and linked packets."""
import struct,sys,random
from pathlib import Path
from linked_cpu_regression import CPU,load_elf
from test_mode7_dual import setup,latch,row,prepare,raw_section,expected_project
from test_mode7_rows import packet,AFFINE_COUNT

def masked_section(end,mode,L,R,sel=0xc1,obj=0xff,tm=None):
    a=raw_section(end,sel,mode=mode,tm=tm if tm is not None else (0x11 if mode==7 else 0x1e),tmw=0x1e,fixed=0xfffe)
    a[36:38]=b"\xff\xff";a[40:42]=b"\xff\x64";a[46:50]=bytes((L,R,L,R));a[52]=obj;a[55]=0x10;a[56]=0xad
    return a

def clip_command(y,n,pixels,L,R):
    b=bytearray(packet(y,n,pixels-(y-128)*256))
    struct.pack_into('>I',b,48,0x24000000|((12+R+1)<<14)|((y+n+16)<<2))
    struct.pack_into('>I',b,52,0x04000000|((12+L)<<14)|((y+16)<<2))
    struct.pack_into('>I',b,56,L<<21)
    return bytes(b)

def truth(n,x,L,R):
    inside=L<=x<=R
    values=[inside ^ bool(n&1) if n&2 else False,inside ^ bool(n&4) if n&8 else False]
    return any(values)

def math_oracle(d):
    L,R,L2,R2=d[46:50];assert (L,R)==(L2,R2)
    bgsel=int.from_bytes(d[36:38],'big');tm=d[58];tmw=d[60];cgad=d[56]
    # Independent scalar coverage: every possible layer/priority/alpha case.
    for x in range(256):
        color_math=truth(d[52]>>4,x,L,R)
        for layer in range(5):
            if not tm&(1<<layer):continue
            nib=(bgsel>>(12-4*layer))&15 if layer<4 else d[52]&15
            hidden=bool(tmw&(1<<layer)) and truth(nib,x,L,R)
            if color_math and (layer!=0 or d[61]!=7):assert hidden,(x,layer)
        for value in range(32):
            # Opaque affine, transparent affine/backdrop, or masked lower BG/OBJ.
            expected=max(0,value-31) if color_math else value
            assert expected==(0 if not L<=x<=R else value)
        if color_math:assert cgad&0x20 and (d[61]!=7 or cgad&1)

def predicate(mem,s,d,layer_set=0):
    c=setup(mem,s);base=c.read(s['sect_queues']);c.memory.update(enumerate(d,base&0x1fffffff));c.write(s['m7_flip_sel'],0xc1);c.write(s['layer_set'],layer_set,1);c.regs[18]=base;c.regs[31]=s['m7_continue'];c.execute(s['m7_mask_bounds'],s['m7_continue'],200)
    return c.regs[2],c.regs[3]

def run(mem,s,slot,L,R,obj,negative=None):
    c=setup(mem,s)
    first=[(y,row(y),0xc0)for y in range(24,107)];second=[(y,row(y),0xc1)for y in range(136,219)]
    for y,r,sel in first+second:latch(c,s,y,r,sel)
    sections=[raw_section(24,0,mode=0),raw_section(107,0xc0),masked_section(136,0,L,R,obj=obj),masked_section(192,7,L,R,obj=obj),masked_section(219,7,33,32,obj=obj),raw_section(240,0,mode=0)]
    if negative:
        for a in sections[2:5]:
            for pos,val in negative:a[pos]=val
    base,event,old,changed=prepare(c,s,sections,slot)
    expected=bytearray(old); commands=b''; bounds=L<=R and (L,R)!=(0,255)
    # Ordinary upper packet exact.
    start=event+0x2000
    for y in range(24,107,8):commands+=packet(y,min(8,107-y),event+0x8000)
    # packet() origin expected FIRST=128; correct address convention for arbitrary start.
    commands=b''.join(packet(y,min(8,107-y),event+0x8000+(128-24)*256)for y in range(24,107,8))
    struct.pack_into('>IH',expected,64,start,len(commands)-1)
    for idx,a,b,offset in [(3,136,192,83),(4,192,219,83+56)]:
        sec=sections[idx];ql,qr=sec[46:48];kind=predicate(mem,s,sec)[0]
        # The predicate may reject any condition without publishing incorrect masking.
        if kind:
            struct.pack_into('>H',expected,idx*64+38,1)
        if kind==1:
            expected[idx*64+58]&=0xfe
            continue
        at=len(commands)
        for y in range(a,b,8):
            tex=event+0x8000+256*(offset+y-a)
            pkt=clip_command(y,min(8,b-y),tex,ql,qr) if kind==2 else packet(y,min(8,b-y),tex-(y-128)*256)
            commands+=pkt
        struct.pack_into('>IH',expected,idx*64,start+at,len(commands)-at-1)
    if predicate(mem,s,sections[2])[0]:struct.pack_into('>H',expected,2*64+38,1)
    assert c.blob(base,len(expected))==expected,(slot,L,R,obj,negative)
    assert c.blob(start,len(commands))==commands,(slot,L,R,obj,negative)
    assert c.read(AFFINE_COUNT)==166
    headers=b''.join(expected_project(y,r,sel)for y,r,sel in first+second)
    assert c.blob(event+0x6000,len(headers))==headers
    # Pure descriptor/packet changes; no write to live PPU data, VRAM, other queue, CGRAM events.
    allowed=[(s[k]&0x1fffffff,n)for k,n in [('m7_cached',4),('m7_saved',144),('m7_affine',8),('m7_dual_active',4)]]
    allowed.extend([((base+64*i)&0x1fffffff,64)for i in range(1,5)])
    allowed.extend([((start)&0x1fffffff,len(commands)),((event+0x6000)&0x1fffffff,len(headers))])
    for addr,n,v in c.memory_writes:
        if addr>=0x4000000:continue
        assert any(a<=addr and addr+n<=a+size for a,size in allowed),(hex(addr),n)

def main(elf):
    m,s=load_elf(elf);count=0
    for mode in (0,7):
        for L,R in [(0,0),(255,255),(0,255),(21,235),(33,32),(0,254),(1,255)]:
            for obj in (0xfb,0xff):
                d=masked_section(192,mode,L,R,obj=obj);math_oracle(d)
                k,xy=predicate(m,s,d);want=0 if (L,R)==(0,255) else 1 if L>R else 2
                assert k==want and (k!=2 or xy==(L<<16|R+1)),(mode,L,R,obj,k,xy)
                count+=1
    # Distinct unsupported sources, no false clipping/backdrop modification.
    rejects=[[(38,0x7f)],[(55,0x11)],[(55,0x30)],[(55,0x50)],[(56,0x8d)],[(56,0x2d)],[(56,0xed)],[(56,0xac)],[(57,1)],[(59,16)],[(60,14)],[(36,0xf3)],[(52,0xf3)],[(52,0xef)],[(53,1)],[(54,1)],[(54,4)],[(49,234)],[(51,0xc0)],[(62,0x80)],[(62,0x20)]]
    for changes in rejects:
        d=masked_section(192,7,21,235)
        for pos,val in changes:d[pos]=val
        assert predicate(m,s,d)==(0,0),changes
        count+=1
    assert predicate(m,s,masked_section(192,7,21,235),1)==(0,0)
    count+=1
    # Linked packet/queue ownership for genuine partial and all-math regions.
    for slot in (0,4):
        for L,R in [(21,235),(0,0),(255,255),(33,32),(0,255)]:
            for obj in (0xfb,0xff):run(m,s,slot,L,R,obj);count+=1
        for changes in [[(55,0x30)],[(60,14)],[(52,0xef)],[(49,234)],[(38,0x7f)]]:run(m,s,slot,21,235,0xff,changes);count+=1
    print('PASS fixed-white masked backdrop/Mode7 predicate, scalar pixel equivalence, both linked queues, exact packet crop, no ordinary/other-layer mutation',count)
if __name__=='__main__':main(Path(sys.argv[1]))
