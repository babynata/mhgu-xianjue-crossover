/* Rename only the known GLSL helper identifiers to avoid Metal's fmin/fmax
 * overload ambiguity. Same-length identifiers, same declarations/arithmetic. */
#include <stddef.h>
typedef void *HANDLE;typedef unsigned long DWORD;
#define IMPORT __declspec(dllimport)
IMPORT HANDLE __stdcall GetModuleHandleW(const unsigned short *);
IMPORT HANDLE __stdcall LoadLibraryW(const unsigned short *);
IMPORT void *__stdcall GetProcAddress(HANDLE,const char *);
IMPORT HANDLE __stdcall GetProcessHeap(void);
IMPORT void *__stdcall HeapAlloc(HANDLE,DWORD,size_t);
IMPORT int __stdcall HeapFree(HANDLE,DWORD,void *);
IMPORT DWORD __stdcall GetEnvironmentVariableA(const char *,char *,DWORD);
typedef void *(__cdecl *Compile)(void *,const char *,size_t,int,const char *,const char *,void *);
extern void shader_names_note(unsigned);
static int identifier(unsigned char c){return (c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_';}
__declspec(dllexport) void *__cdecl shaderc_compile_into_spv(void *compiler,const char *source,size_t size,
    int kind,const char *file,const char *entry,void *options) {
    static const unsigned short dll[]=L"libshaderc_shared.dll";
    HANDLE library=GetModuleHandleW(dll);if(!library)library=LoadLibraryW(dll);
    Compile original=(Compile)GetProcAddress(library,"shaderc_compile_into_spv");
    if(!original)return NULL;
    char flag[4];DWORD n=GetEnvironmentVariableA("MHGU_SHADER_NAMES",flag,sizeof(flag));
    if(n!=1||flag[0]!='1'||!source||size>2*1024*1024)return original(compiler,source,size,kind,file,entry,options);
    char *copy=HeapAlloc(GetProcessHeap(),0,size+1);
    if(!copy)return original(compiler,source,size,kind,file,entry,options);
    for(size_t i=0;i<size;++i)copy[i]=source[i];copy[size]=0;
    unsigned changes=0;
    for(size_t i=0;i+4<=size;++i) {
        if(copy[i]!='f'||(i&&identifier((unsigned char)copy[i-1]))||
           (i+4<size&&identifier((unsigned char)copy[i+4])))continue;
        if((copy[i+1]=='m'&&copy[i+2]=='i'&&copy[i+3]=='n')||
           (copy[i+1]=='m'&&copy[i+2]=='a'&&copy[i+3]=='x')){copy[i]='x';++changes;}
    }
    shader_names_note(changes);
    void *result=original(compiler,copy,size,kind,file,entry,options);
    HeapFree(GetProcessHeap(),0,copy);return result;
}
