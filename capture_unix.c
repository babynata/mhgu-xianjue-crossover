/* Cooperative task donation. No task_for_pid or foreign-process discovery. */
#include "capture_abi.h"
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <servers/bootstrap.h>
#include <pthread.h>
#include <stdatomic.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <bsm/libbsm.h>
#include <libproc.h>
#include <sys/resource.h>
#include <sys/sysctl.h>
#define BAD UINT32_C(0xc000000d)
#define FAIL UINT32_C(0xc0000001)
#define TIMEOUT UINT32_C(0xc00000b5)
#define MIB UINT64_C(1048576)
typedef uint32_t (*unix_function)(void *);
struct donation {
    mach_msg_header_t header; mach_msg_body_t body;
    mach_msg_port_descriptor_t task;
    uint64_t magic, nonce[2], windows_pid, host_pid;
};
static struct {
    struct cap_args identity;
    mach_port_t receiver, peer;
    pthread_t thread;
    atomic_int started, stopping, ready;
} state;
static pthread_mutex_t peer_lock=PTHREAD_MUTEX_INITIALIZER;
static double now(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC_RAW,&t);
    return t.tv_sec*1000.0+t.tv_nsec/1000000.0;
}
static int valid(const struct cap_args *a) {
    return a && a->magic==CAP_MAGIC && (a->nonce[0]|a->nonce[1]) && a->windows_pid &&
        !strncmp(a->service,"local.mhgu.capture.",19) && memchr(a->service,0,128);
}
static int certificate(task_t t,const struct cap_args *a) {
    struct cap_certificate c; mach_vm_size_t n=0;
    return !mach_vm_read_overwrite(t,CAP_META,sizeof(c),(mach_vm_address_t)&c,&n) &&
        n==sizeof(c) && c.magic==CAP_MAGIC && c.nonce[0]==a->nonce[0] &&
        c.nonce[1]==a->nonce[1] && c.gate_closed==1 && !c.inflight && !c.unsafe_async;
}
static int footprint(task_t t,uint64_t *out) {
    task_vm_info_data_t v; mach_msg_type_number_t n=TASK_VM_INFO_COUNT;
    if(task_info(t,TASK_VM_INFO,(task_info_t)&v,&n))return 0;
    *out=v.phys_footprint;return 1;
}
static int memory_pressure_level(void) {
    int level=0;size_t size=sizeof(level);
    if(sysctlbyname("kern.memorystatus_vm_pressure_level",&level,&size,NULL,0)||size!=sizeof(level))return 0;
    return level;
}
static void *receive_task(void *unused) {
    (void)unused;double deadline=now()+2000;
    while(!atomic_load(&state.stopping) && now()<deadline) {
        struct {struct donation m;mach_msg_max_trailer_t trailer;} incoming;
        memset(&incoming,0,sizeof(incoming));
        kern_return_t kr=mach_msg(&incoming.m.header,MACH_RCV_MSG|MACH_RCV_TIMEOUT|
            MACH_RCV_TRAILER_TYPE(MACH_MSG_TRAILER_FORMAT_0)|MACH_RCV_TRAILER_ELEMENTS(MACH_RCV_TRAILER_AUDIT),
            0,sizeof(incoming),state.receiver,10,MACH_PORT_NULL);
        if(kr==MACH_RCV_TIMED_OUT)continue;
        if(kr)break;
        struct donation *m=&incoming.m;
        mach_msg_audit_trailer_t *tr=(void *)((char *)m+((m->header.msgh_size+3)&~3u));
        int pid=0;
        if(m->header.msgh_size!=sizeof(*m) || !(m->header.msgh_bits&MACH_MSGH_BITS_COMPLEX) ||
           m->body.msgh_descriptor_count!=1 || m->task.type!=MACH_MSG_PORT_DESCRIPTOR ||
           m->magic!=CAP_MAGIC || m->nonce[0]!=state.identity.nonce[0] ||
           m->nonce[1]!=state.identity.nonce[1] || m->windows_pid!=state.identity.windows_pid ||
           m->host_pid!=state.identity.expected_host_pid ||
           tr->msgh_trailer_size<sizeof(*tr) ||
           audit_token_to_pid(tr->msgh_audit)!=(pid_t)state.identity.expected_host_pid ||
           pid_for_task(m->task.name,&pid) || pid!=(pid_t)state.identity.expected_host_pid) {
            mach_msg_destroy(&m->header);continue;
        }
        state.peer=m->task.name;atomic_store(&state.ready,1);
        while(!atomic_load(&state.stopping)&&atomic_load(&state.ready)&&now()<deadline)usleep(500);
        pthread_mutex_lock(&peer_lock);
        if(state.peer){mach_port_deallocate(mach_task_self(),state.peer);state.peer=0;}
        atomic_store(&state.ready,0);pthread_mutex_unlock(&peer_lock);return NULL;
    }
    return NULL;
}
static uint32_t reset(void *unused) {
    (void)unused;atomic_store(&state.stopping,1);
    if(atomic_load(&state.started))pthread_join(state.thread,NULL);
    if(state.peer)mach_port_deallocate(mach_task_self(),state.peer);
    if(state.receiver){
        mach_port_mod_refs(mach_task_self(),state.receiver,MACH_PORT_RIGHT_RECEIVE,-1);
        mach_port_deallocate(mach_task_self(),state.receiver);
    }
    memset(&state,0,sizeof(state));return 0;
}
static uint32_t initialize(void *p) {
    struct cap_args *a=p;
    if(!valid(a)||!a->expected_host_pid||atomic_load(&state.started))return BAD;
    state.identity=*a;
    kern_return_t kr=mach_port_allocate(mach_task_self(),MACH_PORT_RIGHT_RECEIVE,&state.receiver);
    if(!kr)kr=mach_port_insert_right(mach_task_self(),state.receiver,state.receiver,MACH_MSG_TYPE_MAKE_SEND);
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    if(!kr)kr=bootstrap_register(bootstrap_port,a->service,state.receiver);
#pragma clang diagnostic pop
    if(kr){reset(NULL);return FAIL;}
    if(pthread_create(&state.thread,NULL,receive_task,NULL)){reset(NULL);return FAIL;}
    atomic_store(&state.started,1);a->host_pid=getpid();return 0;
}
static uint32_t donate(void *p) {
    struct cap_args *a=p;
    if(!valid(a)||!certificate(mach_task_self(),a))return BAD;
    mach_port_t port=0;kern_return_t kr=bootstrap_look_up(bootstrap_port,a->service,&port);
    if(kr)return FAIL;
    struct donation m;memset(&m,0,sizeof(m));
    m.header.msgh_bits=MACH_MSGH_BITS(MACH_MSG_TYPE_COPY_SEND,0)|MACH_MSGH_BITS_COMPLEX;
    m.header.msgh_size=sizeof(m);m.header.msgh_remote_port=port;
    m.body.msgh_descriptor_count=1;m.task.name=mach_task_self();
    m.task.type=MACH_MSG_PORT_DESCRIPTOR;m.task.disposition=MACH_MSG_TYPE_COPY_SEND;
    m.magic=CAP_MAGIC;m.nonce[0]=a->nonce[0];m.nonce[1]=a->nonce[1];
    m.windows_pid=a->windows_pid;m.host_pid=getpid();a->host_pid=getpid();
    kr=mach_msg(&m.header,MACH_SEND_MSG|MACH_SEND_TIMEOUT,sizeof(m),0,0,20,0);
    mach_port_deallocate(mach_task_self(),port);return kr?FAIL:0;
}
struct watchdog {atomic_uint token;atomic_int done,expired;double deadline;};
static void *release_on_timeout(void *p) {
    struct watchdog *w=p;
    while(!atomic_load(&w->done) && now()<w->deadline)usleep(200);
    if(!atomic_load(&w->done)) {
        atomic_store(&w->expired,1);mach_port_t token=atomic_exchange(&w->token,0);
        if(token)mach_port_deallocate(mach_task_self(),token); /* kernel auto-resume */
    }
    return NULL;
}
static int covered(struct cap_args *a,uint64_t start,uint64_t end) {
    for(unsigned i=0;i<a->count && start<end;++i) {
        struct cap_region r=a->regions[i];
        if(r.address>start)return 0;
        if(r.address+r.size>start)start=r.address+r.size;
    }
    return start>=end;
}
static int validate_map(struct cap_args *a) {
    uint64_t address=CAP_GUEST;
    while(address<CAP_GUEST+CAP_WINDOW) {
        mach_vm_address_t start=address;mach_vm_size_t size=0;
        vm_region_basic_info_data_64_t info;mach_msg_type_number_t count=VM_REGION_BASIC_INFO_COUNT_64;
        mach_port_t object=0;
        kern_return_t kr=mach_vm_region(state.peer,&start,&size,VM_REGION_BASIC_INFO_64,(void *)&info,&count,&object);
        if(object)mach_port_deallocate(mach_task_self(),object);
        if(kr==KERN_INVALID_ADDRESS)return 1;
        if(kr||!size||start+size<=address)return 0;
        if(start>=CAP_GUEST+CAP_WINDOW)return 1;
        uint64_t end=start+size;if(end>CAP_GUEST+CAP_WINDOW)end=CAP_GUEST+CAP_WINDOW;
        if((info.protection&VM_PROT_READ) && !covered(a,start,end)) {
            a->host_pid=start;a->peer_pid=end;return 0;
        }
        address=start+size;
    }
    return 1;
}
static uint32_t capture(void *p) {
    struct cap_args *a=p;uint32_t result=FAIL;
    pthread_mutex_lock(&peer_lock);
    if(!valid(a)||!atomic_load(&state.ready)||!a->count||a->count>128 ||
        a->nonce[0]!=state.identity.nonce[0]||a->nonce[1]!=state.identity.nonce[1]) {
        pthread_mutex_unlock(&peer_lock);return BAD;
    }
    a->reason=1;uint64_t previous=CAP_GUEST,total=0;
    unsigned page=(unsigned)getpagesize();
    for(unsigned i=0;i<a->count;++i) {
        struct cap_region r=a->regions[i];
        if(r.address<previous||r.address<CAP_GUEST||r.address>=CAP_GUEST+CAP_WINDOW||
           !r.size||r.size>CAP_GUEST+CAP_WINDOW-r.address||r.size>64*MIB||
           ((r.address|r.size)&(page-1)))goto done;
        previous=r.address+r.size;total+=r.size;
    }
    if(total>2048*MIB)goto done;
    a->reason=2;
    if(!certificate(state.peer,a) || !footprint(mach_task_self(),&a->self_footprint) ||
        !footprint(state.peer,&a->peer_footprint) || a->self_footprint>256*MIB || memory_pressure_level()!=1)goto done;
    uint64_t baseline=a->self_footprint+a->peer_footprint;
    struct watchdog watch;memset(&watch,0,sizeof(watch));
    mach_port_t token=0;a->reason=3;
    double start=now();
    if(task_suspend2(state.peer,&token))goto done;
    atomic_store(&watch.token,token);watch.deadline=start+50;
    pthread_t timer;
    if(pthread_create(&timer,NULL,release_on_timeout,&watch)) {
        mach_port_deallocate(mach_task_self(),token);goto done;
    }
    a->reason=4;
    if(!certificate(state.peer,a))goto resumed;
    if(!validate_map(a)){a->reason=8;goto resumed;}
    a->reason=5;
    for(unsigned i=0;i<a->count;++i) {
        if(atomic_load(&watch.expired)||now()>=watch.deadline){result=TIMEOUT;goto resumed;}
        struct cap_region r=a->regions[i];mach_vm_address_t target=r.address;vm_prot_t prot,max;
        kern_return_t kr=mach_vm_remap(mach_task_self(),&target,r.size,0,
            VM_FLAGS_FIXED|VM_FLAGS_OVERWRITE,state.peer,r.address,TRUE,&prot,&max,VM_INHERIT_NONE);
        if(kr||target!=r.address)goto resumed;
        ++a->mapped;
    }
    if(atomic_load(&watch.expired)||now()>=watch.deadline){result=TIMEOUT;goto resumed;}
    if(!footprint(mach_task_self(),&a->self_footprint)||!footprint(state.peer,&a->peer_footprint) ||
       a->self_footprint>256*MIB||memory_pressure_level()!=1||
       a->self_footprint+a->peer_footprint>baseline+128*MIB)goto resumed;
    result=0;a->reason=0;
resumed:
    atomic_store(&watch.done,1);
    token=atomic_exchange(&watch.token,0);
    if(token) {
        if(task_resume2(token)){result=FAIL;a->reason=6;}
        mach_port_type_t type=0;
        if(!mach_port_type(mach_task_self(),token,&type))mach_port_deallocate(mach_task_self(),token);
    }
    pthread_join(timer,NULL);
    if(atomic_load(&watch.expired)){result=TIMEOUT;a->reason=7;}
    a->elapsed_ms=now()-start;
done:
    if(state.peer){mach_port_deallocate(mach_task_self(),state.peer);state.peer=0;}
    atomic_store(&state.ready,0);pthread_mutex_unlock(&peer_lock);return result;
}
static uint32_t status(void *p) {
    struct cap_args *a=p;if(!valid(a))return BAD;
    if(!footprint(mach_task_self(),&a->self_footprint))return FAIL;
    a->ready=atomic_load(&state.ready);a->host_pid=getpid();
    a->peer_pid=state.identity.expected_host_pid;return 0;
}
static uint64_t measured_pid[2],measured_birth[2];
static uint32_t resources(void *p) {
    struct cap_args *a=p;if(!valid(a)||!a->expected_host_pid)return BAD;
    struct rusage_info_v2 self,peer;
    if(proc_pid_rusage(getpid(),RUSAGE_INFO_V2,(rusage_info_t *)&self)){a->reason=10;return FAIL;}
    if(proc_pid_rusage((pid_t)a->expected_host_pid,RUSAGE_INFO_V2,(rusage_info_t *)&peer)){a->reason=11;return FAIL;}
    unsigned slot;
    for(slot=0;slot<2;++slot)if(!measured_pid[slot]||measured_pid[slot]==a->expected_host_pid)break;
    if(slot==2){a->reason=12;return FAIL;}
    if(measured_pid[slot]&&measured_birth[slot]!=peer.ri_proc_start_abstime){a->reason=13;return FAIL;}
    measured_pid[slot]=a->expected_host_pid;measured_birth[slot]=peer.ri_proc_start_abstime;
    a->self_footprint=self.ri_phys_footprint;a->peer_footprint=peer.ri_phys_footprint;return 0;
}
const unix_function __wine_unix_call_funcs[]={initialize,donate,capture,reset,status,resources};
