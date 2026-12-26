#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Linked Mode 7 horizontal flip and paired-range producer tests."""
import struct,sys
from pathlib import Path
from linked_cpu_regression import CPU,load_elf
from test_mode7_rows import project,packet,AFFINE_COUNT

def expected_project(y,row,sel):
    h,v,a,b,c,d,cx,cy=row
    def clip(z):return (z&1023)-(1024 if z<0 else 0)
    x=(cx<<8)+(a*clip(h-cx)&~63)+(b*clip(v-cy)&~63)+(b*(y+1)&~63)
    z=(cy<<8)+(c*clip(h-cx)&~63)+(d*clip(v-cy)&~63)+(d*(y+1)&~63)
    if sel&1:
        x+=255*a;z+=255*c;a=-a;c=-c
    if not all(-32768<=t<=32767 for t in (a,c)):raise ValueError('step')
    if not all(-0x800000<=t<0x800000 for t in (x,z,x+255*a,z+255*c)):raise ValueError('endpoint')
    return struct.pack('>iihhI',x<<8,z<<8,a,c,0xfc000000 if sel&0x80 else 0)
def row(y):
    return (824,517,-56+(y%10),4+(y%3),93-(y%7),-195-(y%11),952,731)
def raw_section(end,sel,mode=7,flags=0,tm=1,ts=0,tmw=0,tsw=0,fixed=0):
    a=bytearray(64);a[51]=sel;a[57]=ts;a[58]=tm;a[59]=tsw;a[60]=tmw;a[61]=mode;a[62]=flags;a[63]=end
    struct.pack_into('>H',a,38,fixed)
    return a
def setup(mem,s):
    c=CPU(mem.copy());c.allow_rcp_writes=True;c.enforce_hilo_spacing=True
    c.write(s['hvbjoy'],0,1);c.write(s['stat_flags'],0,1);c.write(s['fb_border'],8,1)
    return c
def latch(c,s,y,r,sel,mode=7,flags=0,tm=1,ts=0):
    for n,v in (('m7_gate',mode),('bg_mode',mode),('m7sel',sel),('stat_flags',flags),('tm',tm),('ts',ts)):
        c.write(s[n],v,1)
    c.write(s['cur_line'],y+1,2);c.pattern(y)
    c.memory.update(enumerate(struct.pack('>8h',*r),s['m7hofs']&0x1fffffff))
    c.memory_writes.clear();c.execute(s['m7_latch'],s['m7_latched'],140)
def prepare(c,s,sections,slot,count=None,overflow=0):
    base=c.read(s['sect_queues']+slot);event=c.read(s['hcomp_cgram_event_queues']+slot)
    sections=b''.join(sections);c.memory.update(enumerate(sections,base&0x1fffffff))
    c.write(s['hcomp_cgram_event_count'],count if count is not None else len(sections)//64,2)
    c.write(s['hcomp_cgram_event_overflow'],overflow,1)
    c.pattern(slot);c.regs[13]=slot
    regs,hi,lo=c.regs[:],c.hi,c.lo
    c.memory_writes.clear();c.execute(s['m7_prepare'],s['m7_continue'],900000)
    assert (c.hi,c.lo)==(hi,lo)
    assert all(c.regs[i]==regs[i] for i in (7,12,13,14,*range(16,32)))
    changed=[i for i in range(len(sections)//64) if c.blob(base+64*i,6)!=sections[64*i:64*i+6]]
    return base,event,sections,changed
def checks(mem,s,slot,first,second,sections,ranges):
    c=setup(mem,s)
    for y,r,sel in first+second:latch(c,s,y,r,sel)
    base,event,old,changed=prepare(c,s,sections,slot)
    headers=b''.join(expected_project(y,r,sel)for y,r,sel in first+second)
    assert c.read(AFFINE_COUNT)==len(first)+len(second),(c.read(AFFINE_COUNT),changed,slot)
    assert c.blob(event+0x6000,len(headers))==headers,'header mismatch'
    assert changed==[i for i,start,end,offset in ranges],changed
    commands=b'';expected=bytearray(old)
    for idx,y,end,offset in ranges:
        begin=len(commands)
        for pos in range(y,end,8):
            tex=event+0x8000+256*(offset+pos-y)
            commands+=packet(pos,min(8,end-pos),tex-(pos-128)*256)
        struct.pack_into('>IH',expected,idx*64,event+0x2000+begin,len(commands)-begin-1)
    assert c.blob(base,len(old))==expected
    assert c.blob(event+0x2000,len(commands))==commands
    assert not c.read(s['m7_affine']) and not c.read(s['m7_flip']) and not c.read(s['m7_dual_active'])
    assert not c.read(s['m7_cached'])
    allowed=[(s[k]&0x1fffffff,n)for k,n in (('m7_cached',4),('m7_saved',144),('m7_affine',8),('m7_dual_active',4))]
    allowed.extend([(base+64*i,6)for i,start,end,offset in ranges])
    allowed.extend([(event+0x2000,len(commands)),(event+0x6000,len(headers))])
    allowed=[(a&0x1fffffff,n)for a,n in allowed]
    for a,n,v in c.memory_writes:
        if a>=0x4000000:continue
        assert any(p<=a and a+n<=p+k for p,k in allowed),(hex(a),n)
    return c
def main(elf):
    mem,s=load_elf(elf)
    for slot in (0,4):
        for u_sel in (0,0xc0):
            for l_sel in (1,0xc1):
                first=[(y,row(y),u_sel)for y in range(24,107)]
                second=[(y,row(y),l_sel)for y in range(136,219)]
                sections=[raw_section(24,0,mode=0),raw_section(64,u_sel),raw_section(107,u_sel),
                          raw_section(136,0,mode=0),raw_section(181,l_sel,tm=17,tmw=30,fixed=0xfffe),
                          raw_section(219,l_sel,tm=17,tmw=30),raw_section(240,0,mode=0)]
                checks(mem,s,slot,first,second,sections,[(1,24,64,0),(2,64,107,40),(4,136,181,83),(5,181,219,128)])
    # Upper path remains as before when H-flip is absent, unsupported,
    # fragmented, overlaps unknown color/window ownership, or overflows step.
    for case in ('absent','vflip','transparent','fragmented','window','step','event','mixed_static'):
        c=setup(mem,s);u_sel=0xc0;l_sel=0xc1
        first=[(y,row(y),u_sel)for y in range(24,107)]
        second=[(y,row(y),l_sel)for y in range(136,219)]
        if case=='absent':second=[]
        if case=='vflip':second=[(y,r,0xc3)for y,r,_ in second]
        if case=='transparent':second=[(y,r,0x81)for y,r,_ in second]
        if case=='fragmented':second=second[:20]+second[21:]
        if case=='step':second[5]=(141,(0,0,-32768,0,0,1,0,0),l_sel)
        if case=='mixed_static':second=[(120,(0,0,1024,0,0,256,0,0),0xc0)]+second
        for y,r,sel in first+second:latch(c,s,y,r,sel)
        sections=[raw_section(24,0,mode=0),raw_section(107,u_sel),raw_section(136,0,mode=0),
                  raw_section(219,l_sel,tmw=1 if case=='window' else 30,fixed=1 if case=='fixed' else 0),
                  raw_section(240,0,mode=0)]
        base,event,old,changed=prepare(c,s,sections,0,count=1024 if case=='event' else len(sections))
        assert changed in ([],[1]),(case,changed)
        if case!='event':assert changed==[1],(case,changed)
        if changed:assert c.blob(event+0x6000,16*len(first))==b''.join(project(y,r,sel)for y,r,sel in first)
    # A safe existing fixed-color prefix on the upper run remains identical
    # when the lower run is added. The lower may use the same generic color path.
    for slot in (0,4):
        first=[(y,row(y),0xc0)for y in range(24,107)]
        second=[(y,row(y),0xc1)for y in range(136,219)]
        def color(end,sel):
            a=raw_section(end,sel,fixed=(14<<11)|(8<<6)|(3<<1))
            a[47]=255;a[52]=0x20;a[55:59]=bytes((0x10,0xa1,0,0x11))
            return a
        sections=[raw_section(24,0,mode=0),color(107,0xc0),raw_section(136,0,mode=0),
                  color(219,0xc1),raw_section(240,0,mode=0)]
        commands=[]
        for allrows in (first,first+second):
            c=setup(mem,s);c.write(s['brightness'],16,1)
            for y,r,sel in allrows:latch(c,s,y,r,sel)
            base,event,old,changed=prepare(c,s,sections,slot)
            ptr,n=struct.unpack('>IH',c.blob(base+64,6));upper=c.blob(ptr,n+1)
            assert n+1==((83+7)//8)*64+32
            commands.append(upper)
            if len(allrows)>len(first):
                assert changed==[1,3]
                ptr,n=struct.unpack('>IH',c.blob(base+192,6));lower=c.blob(ptr,n+1)
                assert n+1==((83+7)//8)*64+32 and lower[:24]==upper[:24] and lower[-16:]==upper[-16:]
        assert commands[0]==commands[1]
    print('PASS linked dual affine headers, packet mapping, H-flip, color preservation and conservative fallbacks')
if __name__=='__main__':main(Path(sys.argv[1]))
