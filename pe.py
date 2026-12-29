from pathlib import Path
import struct
class PE:
    def __init__(self,path):
        self.data=Path(path).read_bytes();self.header=struct.unpack_from('<I',self.data,0x3c)[0]
        n=struct.unpack_from('<H',self.data,self.header+6)[0];op=struct.unpack_from('<H',self.data,self.header+20)[0]
        self.sections=[]
        for i in range(n):
            vs,va,rs,rp=struct.unpack_from('<IIII',self.data,self.header+24+op+i*40+8)
            self.sections.append((va,max(vs,rs),rp))
    def off(self,rva):
        for va,size,rp in self.sections:
            if va<=rva<va+size:return rp+rva-va
        raise ValueError('RVA outside sections')
    def text(self,rva):
        o=self.off(rva);return self.data[o:self.data.index(b'\0',o)].decode('ascii')
    def exports(self):
        rva=struct.unpack_from('<I',self.data,self.header+24+112)[0];o=self.off(rva)
        base,nfunc,nnames,funcs,names,ords=struct.unpack_from('<IIIIII',self.data,o+16)
        named={}
        for i in range(nnames):
            ordinal=struct.unpack_from('<H',self.data,self.off(ords)+i*2)[0]
            name=self.text(struct.unpack_from('<I',self.data,self.off(names)+i*4)[0])
            named.setdefault(ordinal,[]).append(name)
        result=[]
        for i in range(nfunc):
            address=struct.unpack_from('<I',self.data,self.off(funcs)+i*4)[0]
            if address:result.append({'ordinal':base+i,'names':named.get(i,[]),'rva':address})
        return result
