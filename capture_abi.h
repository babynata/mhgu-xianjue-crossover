#include <stdint.h>
#define CAP_MAGIC UINT64_C(0x4d48475543415031)
#define CAP_BASE UINT64_C(0x40000000000)
#define CAP_META UINT64_C(0x40100000000)
#define CAP_GUEST UINT64_C(0x10000000000)
#define CAP_WINDOW UINT64_C(0x100000000)
struct cap_region { uint64_t address, size; };
struct cap_args {
    uint64_t magic, nonce[2], windows_pid, expected_host_pid;
    char service[128];
    uint32_t count, ready, reason, mapped;
    uint64_t host_pid, peer_pid, self_footprint, peer_footprint;
    double elapsed_ms;
    struct cap_region regions[128];
};
struct cap_certificate {
    uint64_t magic, nonce[2], gate_closed, inflight, unsafe_async;
};
