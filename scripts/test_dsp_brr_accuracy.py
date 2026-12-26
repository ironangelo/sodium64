#!/usr/bin/env python3
"""Execute all four linked BRR filters against independent integer arithmetic.

The oracle follows the Snes9x1.63 SPC_DSP decode_brr contract. It uses raw,
original synthetic nibbles and half-scaled history; it is not a DAC model.
"""
import argparse,hashlib,json,random
from pathlib import Path
from linked_cpu_regression import CPU, load_elf, signed

def reference(nibbles,shift,filter,p1,p2):
    result=[]
    for nibble in nibbles:
        value=(nibble<<shift)//2 if shift<=12 else (-2048 if nibble<0 else 0)
        full_previous=p1*2
        if filter==1:
            value+=full_previous//2 + (-full_previous)//32
        elif filter==2:
            value+=full_previous-p2+p2//16+(-3*full_previous)//64
        elif filter==3:
            value+=full_previous-p2+(-13*full_previous)//128+(3*p2)//16
        value=max(-32768,min(32767,value))
        half=signed(value*2,16)//2
        result.append(half);p1,p2=half,p1
    return result

def cases():
    result=[]
    for shift in range(16):
        for filter in range(4):
            for nibble in range(-8,8):
                for p1,p2 in ((0,0),(1,-1),(-1,1),(16383,-16384),(-16384,16383)):
                    result.append(([nibble]*4,shift,filter,p1,p2))
    rng=random.Random(0xb22)
    for _ in range(2048):
        result.append(([rng.randrange(-8,8) for _ in range(4)],rng.randrange(16),
                       rng.randrange(4),rng.randrange(-16384,16384),rng.randrange(-16384,16384)))
    return result

def run(cpu,s,case,voice=0,address=0x200,chunk=0):
    ns,shift,filter,p1,p2=case
    packed=sum((n&15)<<(12-4*i) for i,n in enumerate(ns))
    cpu.write(s['apu_ram']+address,(shift<<4)|(filter<<2),1)
    cpu.write(s['apu_ram']+((address+chunk*2+1)&65535),packed>>8,1)
    cpu.write(s['apu_ram']+((address+chunk*2+2)&65535),packed&255,1)
    buffer=s['cur_samples']+16*voice
    for offset,value in ((0,p1),(2,p2),(4,0),(6,0)):cpu.write(buffer+offset,value,2)
    cpu.pattern();cpu.regs[8]=address;cpu.regs[10]=chunk<<14
    cpu.regs[14]=voice;cpu.regs[24]=16*voice+(s['mode_funcs'] if 'dsp_voice_base' in s else 0)
    initial=cpu.regs.copy();hi,lo=cpu.hi,cpu.lo
    observed='dsp_brr_records' in s
    if observed:
        next_slot=cpu.read(s['dsp_brr_next']);completed=cpu.read(s['dsp_brr_count'])
    cpu.memory_writes.clear();cpu.cp_writes.clear()
    before=cpu.steps
    cpu.execute(s['decode_samples'],stop=s['mix_sample'],max_steps=500)
    owned={(buffer+i)&0x1fffffff for i in range(8)}
    owned.update((s['cur_addrs']+16*voice+i)&0x1fffffff for i in range(2))
    if observed:
        record=s['dsp_brr_records']+16*next_slot
        owned.update((record+i)&0x1fffffff for i in range(16))
        for name in ('dsp_brr_next','dsp_brr_count'):
            owned.update((s[name]+i)&0x1fffffff for i in range(4))
    touched={a+i for a,n,v in cpu.memory_writes for i in range(n)}
    assert touched==owned,('decoder wrote outside voice state',touched^owned)
    clobbers={1,3,8,9,11,15,16,17,25}
    assert all(cpu.regs[i]==initial[i] for i in range(32) if i not in clobbers)
    assert (cpu.hi,cpu.lo)==(hi,lo) and not cpu.cp_writes
    if 'brr_group_dispatch' in s:
        assert cpu.regs[3]&0xffffffff==buffer, 'decoder did not restore the voice buffer base'
    out=[signed(cpu.read(buffer+i,2),16) for i in (6,4,2,0)]
    if observed:
        assert cpu.read(record)==(voice<<24)|(((shift<<4)|(filter<<2))<<16)|packed
        assert cpu.read(record+4)==((p1&65535)<<16)|(p2&65535)
        assert [signed(cpu.read(record+8+2*i,2),16) for i in range(4)]==out[::-1]
        assert cpu.read(s['dsp_brr_next'])==(next_slot+1)&31
        assert cpu.read(s['dsp_brr_count'])==(completed+1)&0xffffffff
    return out,cpu.steps-before-1


def aram_wrap_check(memory,s):
    """Check DSP addresses, not only the already-truncated cur_addrs store.

    Pinned ares17813a3c: DSP::voice1/2 uses n16 directory addresses;
    voice3b/brrDecode wraps each byte; voice4 wraps the next block's +9.
    Only original synthetic RAM is used. IPL remains distinct past ARAM.
    """
    class Reads(CPU):
        tracing=False
        def read(self,address,size=4):
            value=super().read(address,size)
            offset=(address-s['apu_ram'])&0xffffffff
            if self.tracing and offset<0x10400:self.reads.append((offset,size,value))
            return value
    cpu=Reads(memory.copy())
    ram=s['apu_ram'];counts={'payload':0,'advance':0,'end':0,'kon':0,'loop':0}
    def begin():cpu.reads=[];cpu.tracing=True
    def check_reads(expected):
        cpu.tracing=False
        assert cpu.reads==expected,('DSP ARAM reads',cpu.reads,expected)
    # Each pair has a case where only byte2 crosses, and one where byte1 does.
    pairs=((0x200,3),(0xfffe,0),(0xffff,0),(0xfffc,1),(0xfffd,1),
           (0xfffa,2),(0xfffb,2),(0xfff8,3),(0xfff9,3))
    for voice in range(8):
        case=([1,2,3,4],8+voice,voice&3,17,-9)
        for address,chunk in pairs:
            begin();actual,_=run(cpu,s,case,voice,address,chunk)
            check_reads([(address,1,((8+voice)<<4)|((voice&3)<<2)),
                         ((address+chunk*2+1)&65535,1,0x12),
                         ((address+chunk*2+2)&65535,1,0x34)])
            assert actual==reference(*case),('wrapped BRR output',voice,address,chunk)
            counts['payload']+=1
    for voice in (0,7):
        for old in (0x200,0xfff7,0xfffa,0xffff):
            for flags in (0,2):
                address=(old+9)&65535
                cpu.write(ram+old,flags,1);cpu.write(ram+address,0x80,1)
                cpu.write(ram+((address+1)&65535),0x12,1)
                cpu.write(ram+((address+2)&65535),0x34,1)
                cpu.write(s['cur_addrs']+voice*16,old,2)
                for i in range(4):cpu.write(s['cur_samples']+voice*16+i*2,0,2)
                cpu.pattern();cpu.regs[10]=0x10000;cpu.regs[14]=voice;cpu.regs[24]=voice*16
                begin();cpu.execute(s['decode_chunk'],stop=s['mix_sample'])
                check_reads([(old,1,flags),(address,1,0x80),
                             ((address+1)&65535,1,0x12),((address+2)&65535,1,0x34)])
                assert cpu.read(s['cur_addrs']+voice*16,2)==address
                assert [signed(cpu.read(s['cur_samples']+voice*16+i,2),16) for i in (6,4,2,0)]==[128,256,384,512]
                counts['advance']+=1
        cpu.write(ram+0xffff,1,1);cpu.write(s['cur_addrs']+voice*16,0xffff,2)
        cpu.write(s['enabled'],1<<voice,1)
        samples=cpu.blob(s['dsp_pitches'],128)
        cpu.pattern();cpu.regs[10]=0x10000;cpu.regs[14]=voice
        cpu.regs[24]=voice*16;cpu.regs[29]=1<<voice
        begin();cpu.execute(s['decode_chunk'],stop=s['next_voice'])
        check_reads([(0xffff,1,1)])
        assert cpu.read(s['enabled'],1)==0 and cpu.regs[29]==0
        assert cpu.read(s['cur_addrs']+voice*16,2)==0xffff
        assert cpu.blob(s['dsp_pitches'],128)==samples
        counts['end']+=1
        for directory,source in ((0x20,0),(0xff,0x3f),(0xff,0x40),(0xfe,0x80),(0xfd,0xc0),(0xff,0xff)):
            entry=((directory<<8)+source*4)&65535
            target=0x3456+voice*0x20
            cpu.write(s['dsp_regs']+0x5d,directory,1)
            cpu.write(s['dsp_regs']+voice*16+4,source,1)
            cpu.write(s['dsp_regs']+voice*16+5,0,1)
            cpu.write(s['dsp_regs']+voice*16+7,64,1)
            for offset in (0,2):
                cpu.write(ram+entry+offset,target&255,1)
                cpu.write(ram+entry+offset+1,target>>8,1)
            cpu.write(s['dsp_addr'],0x4c,1);cpu.write(s['enabled'],0,1)
            cpu.pattern();cpu.regs[5]=1<<voice
            # KON must clear exactly the selected history and preserve
            # pitches and all neighboring histories, including voice 7.
            base=s['dsp_pitches']
            for j in range(128):cpu.write(base+j,j+1,1)
            expected=bytearray(cpu.blob(base,128))
            expected[voice*16+8:voice*16+16]=bytes(8)
            begin();cpu.execute(s['write_dspdata'])
            assert cpu.blob(base,128)==expected
            check_reads([(entry,2,((target&255)<<8)|(target>>8))])
            assert cpu.read(s['cur_addrs']+voice*16,2)==target
            counts['kon']+=1
            cpu.write(ram+0x6000,3,1);cpu.write(s['cur_addrs']+voice*16,0x6000,2)
            cpu.pattern();cpu.regs[10]=0x10000;cpu.regs[14]=voice;cpu.regs[24]=voice*16
            begin();cpu.execute(s['decode_chunk'],stop=s['decode_samples'])
            check_reads([(0x6000,1,3),(entry+2,2,((target&255)<<8)|(target>>8))])
            assert cpu.regs[8]==target
            counts['loop']+=1
    return counts


def mutate(cpu,start,end,predicate,transform):
    candidates=[pc for pc in range(start,end,4) if predicate(cpu.read(pc))]
    assert len(candidates)==1,(hex(start),len(candidates))
    pc=candidates[0];old=cpu.read(pc);cpu.write(pc,transform(old))
    return pc,old

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf',type=Path);parser.add_argument('--legacy-elf',type=Path)
    parser.add_argument('--json-output',type=Path)
    args=parser.parse_args()
    memory,s=load_elf(args.elf);cpu=CPU(memory)
    if args.legacy_elf:
        legacy,ls=load_elf(args.legacy_elf);previous=CPU(legacy)
    assert 'brr_range_ready' in s and 'brr_group_dispatch' in s
    assert s['cur_samples']%8==0, 'descending store loop requires aligned voice buffers'
    if args.legacy_elf: assert 'brr_range_ready' not in ls
    data=cases();compiled=0;maximum=0;legacy_mismatch=[0]*4
    for case in data:
        expected=reference(*case)
        if args.legacy_elf:
            old,_=run(previous,ls,case)
            legacy_mismatch[case[2]]+=int(old!=expected)
        for voice in range(8):
            actual,steps=run(cpu,s,case,voice)
            assert actual==expected,(voice,case,actual,expected)
            compiled+=1;maximum=max(maximum,steps)
    if args.legacy_elf: assert legacy_mismatch==[321,1730,1778,1831]
    mutations=[
        ('signed_filter_floor',s['filter_1'],s['filter_2'],
         lambda w:w==((17<<16)|(15<<11)|35),lambda w:0,
         ([-8]*4,0,1,1,-1)),
        ('invalid_range_mask',s['decode_samples'],s['brr_group_dispatch'],
         lambda w:w>>26==12 and w&0xffff==0x8888,lambda w:(w&~0xffff)|0xffff,
         ([1,4,-7,-1],13,0,0,0)),
        ('saturation',s['filter_2'],s['filter_3'],
         lambda w:w==((15<<21)|(15<<11)|39),lambda w:0,
         ([7]*4,12,2,16383,-16384)),
        ('negative_saturation',s['filter_3'],s['brr_group_done'],
         lambda w:w==((15<<21)|(15<<11)|39),lambda w:0,
         ([-8]*4,12,3,-16384,16383)),
        ('filter_3_carried_history',s['filter_3'],s['brr_group_done'],
         lambda w:w==((11<<16)|(25<<11)|(4<<6)|3),lambda w:w^(1<<6),
         ([1,4,-7,-1],8,3,11,-5)),
        ('signed_15bit_storage',s['filter_1'],s['filter_2'],
         lambda w:w>>26==0 and w&63==0 and w>>6&31==17,
         lambda w:(w&~(31<<6))|(16<<6),
         ([7]*4,12,1,16383,0)),
        ('history_recurrence',s['filter_2'],s['filter_3'],
         lambda w:w>>26==0 and w&63 in (33,37) and w>>21&31==8 and w>>16&31==0 and w>>11&31==17,
         lambda w:0,([1,4,-7,-1],8,2,11,-5)),
        ('four_store_extent',s['filter_2'],s['filter_3'],
         lambda w:w>>26==12 and w&0xffff==6,lambda w:(w&~0xffff)|4,
         ([1,4,-7,-1],8,2,11,-5))]
    rejected=[]
    for name,start,end,predicate,transform,case in mutations:
        pc,old=mutate(cpu,start,end,predicate,transform)
        try:
            if name=='four_store_extent':
                try:
                    run(CPU(memory.copy()),s,case,7)
                except AssertionError as error:
                    assert error.args and error.args[0][0]=='decoder wrote outside voice state'
                else:
                    raise AssertionError('mutation escaped store ownership check')
            else:
                actual,_=run(cpu,s,case,7)
                assert actual!=reference(*case),('mutation escaped independent oracle',name)
        finally:
            cpu.write(pc,old)
        rejected.append(name)
    wrap_cases=aram_wrap_check(memory,s)
    wrap_faults=[]
    for label in ('dsp_kon_dir_wrap','dsp_loop_dir_wrap','dsp_brr_advance_wrap',
                  'dsp_brr_first_wrap','dsp_brr_second_wrap'):
        pc=s[label];word=cpu.read(pc)
        assert word>>26==12 and word&65535==65535,('expected ANDI16',label)
        cpu.write(pc,0)
        try:
            try:aram_wrap_check(memory,s)
            except AssertionError as error:
                assert error.args and isinstance(error.args[0],tuple) and error.args[0][0]=='DSP ARAM reads',('unexpected wrap fault',label,error.args)
            else:raise AssertionError(('ARAM wrap mutation escaped',label))
        finally:cpu.write(pc,word)
        wrap_faults.append({'mutation':label,'detected_by':'DSP ARAM reads'})
    proof=dict(passed=True,compiled_voice_cases=compiled,synthetic_blocks=len(data),
               legacy_different_blocks_by_filter=legacy_mismatch,
               negative_mutations_rejected=rejected,maximum_decoder_instructions=maximum,
               aram_wrap_cases=wrap_cases,aram_wrap_faults_rejected=wrap_faults,
               aram_wrap_reference='ares17813a3c voice1/2, voice3b, voice4 and brrDecode n16 addresses',
               only_voice_samples_and_current_address_written='dsp_brr_records' not in s,
               only_voice_state_and_optional_trace_owned_bytes_written=True,
               unrelated_gprs_hi_lo_cp0_preserved=True,
               range_filter_rounding_and_storage_match_reference=True,
               oracle_reference='Snes9x1.63 SPC_DSP decode_brr',
               external_cpp_reference_executed_here=False,
               native_trace_fields_checked='dsp_brr_records' in s,
               physical_audio_fidelity_claim=False,commercial_data=False,
               elf_sha256=hashlib.sha256(args.elf.read_bytes()).hexdigest(),
               legacy_elf_sha256=hashlib.sha256(args.legacy_elf.read_bytes()).hexdigest() if args.legacy_elf else None)
    if args.json_output:args.json_output.write_text(json.dumps(proof,indent=2)+'\n')
    print(json.dumps(proof,indent=2),flush=True)

if __name__=='__main__':main()
