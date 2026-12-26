"""Exact linked arithmetic-handler byte contract. Not hardware timing."""
from pathlib import Path
import sys,json
R=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(R/'scripts'))
from linked_cpu_regression import load_elf,CPU,RETURN,sx32
def run(path):
    mem,s=load_elf(path);c=CPU(mem)
    out={'mul_cases':0,'div_cases':0,'mul_bad':0,'div_bad':0,'preserve_bad':0,'bus0_high_bad':0,'baseline_examples':[]}
    def call(fn,raw):
        c.regs[31]=sx32(RETURN);c.regs[5]=raw
        c.memory_writes=[]
        assert c.execute(s[fn],max_steps=60)=='return'
        if c.regs[5]!=raw:out['preserve_bad']+=1
    def rec(kind,args,expected,got):
        out[kind+'_cases']+=1
        if got!=expected:
            out[kind+'_bad']+=1
            if args[-1]<=255:out['bus0_high_bad']+=1
            if len(out['baseline_examples'])<8:out['baseline_examples'].append({'kind':kind,'input':args,'expected':expected,'actual':got})
    # Exhaust every 16-bit source register for a representative multiplicand 0x7d.
    # Complement exhaustive low byte across boundary/high multiplicands.
    for multiplier,raws in [(0x7d,range(65536))]+[(m,[h*256+b for h in (0,1,4,127,255) for b in range(256)]) for m in (0,1,0x7f,0x80,0xff)]:
        c.write(s['wrmpya'],multiplier,1)
        for raw in raws:
            call('write_wrmpyb',raw);lo=raw&255
            rec('mul',(multiplier,raw),((multiplier*lo)&65535,lo),(c.read(s['rdmpy'],2),c.read(s['rddiv'],2)))
    for numerator in (0,1,0x80,0x100,0x1234,0x7fff,0x8000,0xffff):
        c.write(s['wrdiva'],numerator,2)
        for raw in [h*256+b for h in (0,1,4,127,255) for b in range(256)]:
            call('write_wrdivb',raw);lo=raw&255
            expect=(numerator//lo,numerator%lo) if lo else (0xffff,numerator)
            rec('div',(numerator,raw),expect,(c.read(s['rddiv'],2),c.read(s['rdmpy'],2)))
    return out
if __name__ == '__main__':
    path=Path(sys.argv[1]) if len(sys.argv)>1 else R/'build/sodium64.elf'
    result=run(path)
    print(json.dumps(result,indent=2))
    assert all(result[k]==0 for k in ('mul_bad','div_bad','preserve_bad','bus0_high_bad')), '8-bit arithmetic register write contract failed'
