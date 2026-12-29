/* Bounded metadata-only Vulkan observation. Calls/arguments/results are unchanged. */
#include "engine_module_api.h"
#include <stdint.h>
#include <stddef.h>
#define IMPORT __declspec(dllimport)
typedef void *Handle;typedef unsigned long DWORD;typedef uint64_t Object;
IMPORT Handle __stdcall GetModuleHandleW(const unsigned short *);
IMPORT void *__stdcall GetProcAddress(Handle,const char *);
IMPORT int __stdcall VirtualProtect(void *,size_t,DWORD,DWORD *);
IMPORT void __stdcall AcquireSRWLockExclusive(void *);
IMPORT void __stdcall ReleaseSRWLockExclusive(void *);
static void *mutex;
static void (*logger)(const char *,...);
static unsigned notes,frames,begins,depth_begins;
struct image_info {uint32_t type;const void *next;uint32_t flags,kind,format,w,h,d,levels,layers,samples,tiling,usage;};
struct view_info {uint32_t type;const void *next;uint32_t flags;Object image;uint32_t kind,format;};
struct attachment {uint32_t flags,format,samples,load,store,stencil_load,stencil_store,initial,final;};
struct pass_info {uint32_t type;const void *next;uint32_t flags,count;const struct attachment *attachments;};
struct framebuffer_info {uint32_t type;const void *next;uint32_t flags;Object pass;uint32_t count;const Object *views;uint32_t w,h,layers;};
struct begin_info {uint32_t type;const void *next;Object pass,framebuffer;};
struct image {Object id;uint32_t format,w,h,usage,samples;};
struct view {Object id,image;};
struct framebuffer {Object id;unsigned depth;};
static struct image images[64];static struct view views[128];static struct framebuffer framebuffers[128];
static unsigned image_count,view_count,framebuffer_count;
static int same(const char *a,const char *b){while(*a&&*a==*b){++a;++b;}return *a==*b;}
#define NOTE(...) do {if(logger&&notes++<256)logger(__VA_ARGS__);}while(0)
static int depth_format(unsigned f){return f>=124&&f<=130;}
typedef int (__stdcall *Create)(Handle,const void *,const void *,Object *);
typedef void (__stdcall *Begin)(Handle,const struct begin_info *,unsigned);
typedef int (__stdcall *Present)(Handle,const void *);
static Create create_image,create_view,create_pass,create_framebuffer;
static Begin begin_pass;static Present present;
static int __stdcall observe_image(Handle dev,const struct image_info *info,const void *alloc,Object *out){
    int result=create_image(dev,info,alloc,out);
    if(!result&&info&&out&&depth_format(info->format)){
        AcquireSRWLockExclusive(&mutex);
        unsigned i=0;while(i<image_count&&images[i].id!=*out)++i;
        if(i<64){if(i==image_count)++image_count;images[i]=(struct image){*out,info->format,info->w,info->h,info->usage,info->samples};}
        NOTE("[RenderObserve] depth image fmt=%u size=%ux%u samples=%u usage=%#x tracked=%u\n",info->format,info->w,info->h,info->samples,info->usage,i<64);
        ReleaseSRWLockExclusive(&mutex);
    }return result;
}
static int __stdcall observe_view(Handle dev,const struct view_info *info,const void *alloc,Object *out){
    int result=create_view(dev,info,alloc,out);
    if(!result&&info&&out){
        AcquireSRWLockExclusive(&mutex);
        unsigned i=0;while(i<view_count&&views[i].id!=*out)++i;
        if(depth_format(info->format)){
            if(i<128){if(i==view_count)++view_count;views[i]=(struct view){*out,info->image};}
            NOTE("[RenderObserve] depth view fmt=%u tracked=%u\n",info->format,i<128);
        }else if(i<view_count)views[i].image=0;
        ReleaseSRWLockExclusive(&mutex);
    }return result;
}
static int __stdcall observe_pass(Handle dev,const struct pass_info *info,const void *alloc,Object *out){
    int result=create_pass(dev,info,alloc,out);
    if(!result&&info&&info->attachments&&info->count<16){
        AcquireSRWLockExclusive(&mutex);
        for(unsigned i=0;i<info->count;++i)if(depth_format(info->attachments[i].format))
            NOTE("[RenderObserve] renderpass depth fmt=%u samples=%u load=%u store=%u\n",info->attachments[i].format,info->attachments[i].samples,info->attachments[i].load,info->attachments[i].store);
        ReleaseSRWLockExclusive(&mutex);
    }return result;
}
static int __stdcall observe_framebuffer(Handle dev,const struct framebuffer_info *info,const void *alloc,Object *out){
    int result=create_framebuffer(dev,info,alloc,out);
    if(!result&&info&&out&&info->views&&info->count<16){
        AcquireSRWLockExclusive(&mutex);unsigned depth=0;
        for(unsigned a=0;a<info->count;++a)for(unsigned v=0;v<view_count;++v)if(views[v].image&&views[v].id==info->views[a]){depth=1;break;}
        unsigned f=0;while(f<framebuffer_count&&framebuffers[f].id!=*out)++f;
        if(f<128){if(f==framebuffer_count)++framebuffer_count;framebuffers[f]=(struct framebuffer){*out,depth};}
        if(depth)NOTE("[RenderObserve] depth framebuffer size=%ux%u attachments=%u tracked=%u\n",info->w,info->h,info->count,f<128);
        ReleaseSRWLockExclusive(&mutex);
    }return result;
}
static void __stdcall observe_begin(Handle cb,const struct begin_info *info,unsigned contents){
    if(info){
        AcquireSRWLockExclusive(&mutex);++begins;
        for(unsigned i=0;i<framebuffer_count;++i)if(framebuffers[i].id==info->framebuffer&&framebuffers[i].depth){++depth_begins;break;}
        ReleaseSRWLockExclusive(&mutex);
    }begin_pass(cb,info,contents);
}
static int __stdcall observe_present(Handle queue,const void *info){
    int result=present(queue,info);
    AcquireSRWLockExclusive(&mutex);++frames;
    if(frames==1||frames==300||frames==1800||frames==5400)
        NOTE("[RenderObserve] presented=%u renderpass_begins=%u depth_begins=%u images=%u views=%u result=%d\n",frames,begins,depth_begins,image_count,view_count,result);
    ReleaseSRWLockExclusive(&mutex);return result;
}
struct patch {const char *name;uintptr_t replacement;uintptr_t *slot,prior;};
static struct patch patches[]={
    {"vkCreateImage",(uintptr_t)observe_image,0,0},{"vkCreateImageView",(uintptr_t)observe_view,0,0},
    {"vkCreateRenderPass",(uintptr_t)observe_pass,0,0},{"vkCreateFramebuffer",(uintptr_t)observe_framebuffer,0,0},
    {"vkCmdBeginRenderPass",(uintptr_t)observe_begin,0,0},{"vkQueuePresentKHR",(uintptr_t)observe_present,0,0}};
static void shutdown_module(void){
    for(unsigned i=0;i<6;++i)if(patches[i].slot){DWORD old,unused;
        if(*patches[i].slot==patches[i].replacement&&VirtualProtect(patches[i].slot,sizeof(uintptr_t),4,&old)){
            __atomic_store_n(patches[i].slot,patches[i].prior,__ATOMIC_SEQ_CST);
            VirtualProtect(patches[i].slot,sizeof(uintptr_t),old,&unused);
        }
    }
}
MHGU_ENGINE_MODULE_EXPORT const uint32_t mhgu_engine_module_api=1;
MHGU_ENGINE_MODULE_EXPORT bool mhgu_engine_module_entry(const MhguHost *host,MhguEngineModule *out){
    if(!host||!out||host->api<1||!same(host->port_version,"0.24.1"))return false;
    Handle vk=GetModuleHandleW(L"vulkan-1.dll");if(!vk)return false;
    create_image=(Create)GetProcAddress(vk,"vkCreateImage");create_view=(Create)GetProcAddress(vk,"vkCreateImageView");
    create_pass=(Create)GetProcAddress(vk,"vkCreateRenderPass");create_framebuffer=(Create)GetProcAddress(vk,"vkCreateFramebuffer");
    begin_pass=(Begin)GetProcAddress(vk,"vkCmdBeginRenderPass");present=(Present)GetProcAddress(vk,"vkQueuePresentKHR");
    if(!create_image||!create_view||!create_pass||!create_framebuffer||!begin_pass||!present)return false;
    logger=host->log;unsigned installed=0;
    unsigned char *base=GetModuleHandleW(NULL);uint32_t pe=*(uint32_t *)(base+0x3c);
    uint32_t *d=(void *)(base+*(uint32_t *)(base+pe+24+120));
    for(;d[3];d+=5){if(!d[0])continue;
        uint64_t *names=(void *)(base+d[0]);uintptr_t *addresses=(void *)(base+d[4]);
        for(unsigned i=0;names[i];++i){if(names[i]>>63)continue;
            for(unsigned p=0;p<6;++p)if(same((char *)(base+names[i]+2),patches[p].name)){
                uintptr_t expected=(uintptr_t)GetProcAddress(vk,patches[p].name);
                if(addresses[i]!=expected)continue;
                DWORD old,unused;if(!VirtualProtect(addresses+i,sizeof(uintptr_t),4,&old))continue;
                patches[p].prior=addresses[i];patches[p].slot=addresses+i;
                __atomic_store_n(addresses+i,patches[p].replacement,__ATOMIC_SEQ_CST);
                VirtualProtect(addresses+i,sizeof(uintptr_t),old,&unused);++installed;
            }
        }
    }
    NOTE("[RenderObserve] imports observed=%u/6; metadata only; max_notes=256\n",installed);
    if(installed!=6){shutdown_module();return false;}
    out->name="Bounded render metadata observation";out->shutdown=shutdown_module;return true;
}
