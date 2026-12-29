/* Application-specific guest-window PSS subset, explicit cooperative enrollment. */
#define _WIN32_WINNT 0x0601
#define WIN32_LEAN_AND_MEAN
#include "win_abi.h"

#define EXPORT __declspec(dllexport)
#define MAX_SNAPSHOTS 1
#define RPC_MAGIC 0x53535043u
#define RPC_CAPTURE 1u
#define RPC_FREE 2u

#pragma pack(push, 1)
struct request {
    uint32_t magic, version, operation, source_pid;
    uint64_t backend_id, cookie;
};
struct response {
    uint32_t magic, status, clone_pid, reserved;
    uint64_t backend_id, capture_ns;
};
#pragma pack(pop)

struct snapshot {
    uintptr_t token;
    uint64_t backend_id;
    HANDLE clone;
    uint64_t expires;
    DWORD state; /* 0 free, 1 reservation, 2 live, 3 closing */
};

struct test_stats { DWORD live, reserved, closing, capacity; };
static SRWLOCK lock = SRWLOCK_INIT;
static struct snapshot snapshots[MAX_SNAPSHOTS];
static WCHAR broker_pipe[256];
static DWORD enrolled_source;
static uint64_t session_cookie;
static uintptr_t next_token = UINT64_C(0x5053530000000001);

static int find_token(uintptr_t token) {
    for (int i = 0; i < MAX_SNAPSHOTS; ++i)
        if (snapshots[i].state == 2 && snapshots[i].token == token) return i;
    return -1;
}

static DWORD rpc(DWORD operation, uint64_t backend_id, struct response *response) {
    struct request request = {RPC_MAGIC, 1, operation, enrolled_source, backend_id, session_cookie};
    DWORD bytes = 0;
    memset(response, 0, sizeof(*response));
    uint64_t deadline = GetTickCount64() + 2000;
    HANDLE pipe;
    for (;;) {
        pipe = CreateFileW(broker_pipe, 0xc0000000, 0, NULL, 3, 0, NULL);
        if (pipe != (HANDLE)(intptr_t)-1) break;
        DWORD error = GetLastError();
        if (error != 231) return error;
        if (GetTickCount64() >= deadline) return 1460;
        Sleep(1); /* the preceding reply may still be draining on the one-instance pipe */
    }
    DWORD mode = 3, error = ERROR_SUCCESS;
    if (!SetNamedPipeHandleState(pipe, &mode, NULL, NULL) ||
        !WriteFile(pipe, &request, sizeof(request), &bytes, NULL) || bytes != sizeof(request)) {
        error = GetLastError(); if (!error) error = ERROR_INVALID_DATA;
    } else {
        for (;;) {
            if (ReadFile(pipe, response, sizeof(*response), &bytes, NULL)) break;
            error = GetLastError();
            if (error != 232) break;
            if (GetTickCount64() >= deadline) { error = 1460; break; }
            error = 0; Sleep(1);
        }
    }
    if (!error && bytes == sizeof(*response)) {
        BYTE acknowledged = 0xa5; DWORD acknowledged_bytes = 0;
        /* Receipt permits prompt disconnect without discarding an unread reply.
         * This optional v1 trailer does not alter the actual operation status. */
        WriteFile(pipe, &acknowledged, 1, &acknowledged_bytes, NULL);
    }
    CloseHandle(pipe);
    if (error) return error;
    if (bytes != sizeof(*response) || response->magic != RPC_MAGIC) return ERROR_INVALID_DATA;
    return response->status;
}

EXPORT DWORD WINAPI PssTestConfigureBrokerW(const WCHAR *pipe_name, DWORD source_pid, uint64_t cookie) {
    static const WCHAR prefix[] = L"\\\\.\\pipe\\SnapshotPoc-";
    if (!pipe_name || !source_pid || !cookie) return ERROR_INVALID_PARAMETER;
    size_t length = 0;
    while (length < 256 && pipe_name[length]) ++length;
    if (length >= 256 || length < sizeof(prefix) / sizeof(*prefix) - 1 ||
        memcmp(pipe_name, prefix, sizeof(prefix) - sizeof(WCHAR))) return ERROR_INVALID_PARAMETER;
    AcquireSRWLockExclusive(&lock);
    for (int i = 0; i < MAX_SNAPSHOTS; ++i) {
        if (snapshots[i].state) {
            ReleaseSRWLockExclusive(&lock);
            return ERROR_BUSY;
        }
    }
    memcpy(broker_pipe, pipe_name, (length + 1) * sizeof(WCHAR));
    enrolled_source = source_pid;
    session_cookie = cookie;
    ReleaseSRWLockExclusive(&lock);
    return ERROR_SUCCESS;
}

EXPORT DWORD WINAPI PssCaptureSnapshot(HANDLE source, DWORD flags, DWORD context_flags, HANDLE *output) {
    if (!output) return ERROR_INVALID_PARAMETER;
    *output = NULL;
    if (flags != 1 || context_flags) return ERROR_NOT_SUPPORTED;
    DWORD pid = GetProcessId(source);
    if (!pid) return ERROR_INVALID_HANDLE;
    DWORD exit_code = 0;
    if (!GetExitCodeProcess(source, &exit_code)) return GetLastError();
    if (exit_code != STILL_ACTIVE) return ERROR_INVALID_HANDLE;
    AcquireSRWLockExclusive(&lock);
    if (!enrolled_source || !broker_pipe[0]) {
        ReleaseSRWLockExclusive(&lock);
        return ERROR_NOT_READY;
    }
    if (pid != enrolled_source) {
        ReleaseSRWLockExclusive(&lock);
        return ERROR_ACCESS_DENIED;
    }
    int slot = -1;
    for (int i = 0; i < MAX_SNAPSHOTS; ++i) if (!snapshots[i].state) { slot = i; break; }
    if (slot < 0) {
        ReleaseSRWLockExclusive(&lock);
        return ERROR_NOT_ENOUGH_MEMORY;
    }
    snapshots[slot].state = 1;
    uintptr_t token = next_token++;
    ReleaseSRWLockExclusive(&lock);

    struct response response;
    memset(&response, 0, sizeof(response));
    BYTE permission_probe = 0;
    SIZE_T permission_bytes = 0;
    DWORD status = ERROR_SUCCESS;
    if (!ReadProcessMemory(source, (const void *)UINT64_C(0x40000000000),
                           &permission_probe, 1, &permission_bytes)) status = GetLastError();
    if (!status && permission_bytes != 1) status = ERROR_PARTIAL_COPY;
    if (!status) status = rpc(RPC_CAPTURE, 0, &response);
    HANDLE clone = NULL;
    if (!status && (!response.clone_pid || !response.backend_id || response.clone_pid == pid))
        status = ERROR_INVALID_DATA;
    if (!status) {
        clone = OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION |
                            PROCESS_VM_READ | PROCESS_TERMINATE | SYNCHRONIZE, FALSE, response.clone_pid);
        if (!clone) status = GetLastError();
    }
    if (status) {
        if (response.backend_id) {
            struct response ignored;
            rpc(RPC_FREE, response.backend_id, &ignored);
        }
        AcquireSRWLockExclusive(&lock);
        memset(&snapshots[slot], 0, sizeof(snapshots[slot]));
        ReleaseSRWLockExclusive(&lock);
        return status;
    }
    AcquireSRWLockExclusive(&lock);
    snapshots[slot].token = token;
    snapshots[slot].backend_id = response.backend_id;
    snapshots[slot].clone = clone;
    snapshots[slot].expires = GetTickCount64() + 2000;
    snapshots[slot].state = 2;
    ReleaseSRWLockExclusive(&lock);
    *output = (HANDLE)token;
    return ERROR_SUCCESS;
}

EXPORT DWORD WINAPI PssQuerySnapshot(HANDLE snapshot, DWORD information_class, void *buffer, DWORD length) {
    AcquireSRWLockShared(&lock);
    int slot = find_token((uintptr_t)snapshot);
    if (slot < 0) { ReleaseSRWLockShared(&lock); return ERROR_INVALID_HANDLE; }
    if (GetTickCount64() >= snapshots[slot].expires) { ReleaseSRWLockShared(&lock); return ERROR_INVALID_HANDLE; }
    if (information_class != 1) {
        ReleaseSRWLockShared(&lock);
        return information_class <= 7 ? ERROR_NOT_FOUND : ERROR_INVALID_PARAMETER;
    }
    if (!buffer) { ReleaseSRWLockShared(&lock); return ERROR_INVALID_PARAMETER; }
    if (length < sizeof(HANDLE)) { ReleaseSRWLockShared(&lock); return ERROR_BAD_LENGTH; }
    memcpy(buffer, &snapshots[slot].clone, sizeof(HANDLE));
    ReleaseSRWLockShared(&lock);
    return ERROR_SUCCESS;
}

EXPORT DWORD WINAPI PssFreeSnapshot(HANDLE owner, HANDLE snapshot) {
    DWORD owner_pid = GetProcessId(owner);
    if (!owner_pid) return ERROR_INVALID_HANDLE;
    if (owner_pid != GetCurrentProcessId()) return ERROR_NOT_SUPPORTED;
    AcquireSRWLockExclusive(&lock);
    int slot = find_token((uintptr_t)snapshot);
    if (slot < 0) { ReleaseSRWLockExclusive(&lock); return ERROR_INVALID_HANDLE; }
    snapshots[slot].state = 3;
    HANDLE clone = snapshots[slot].clone;
    uint64_t backend_id = snapshots[slot].backend_id;
    ReleaseSRWLockExclusive(&lock);
    struct response response;
    DWORD status = rpc(RPC_FREE, backend_id, &response);
    CloseHandle(clone);
    AcquireSRWLockExclusive(&lock);
    memset(&snapshots[slot], 0, sizeof(snapshots[slot]));
    ReleaseSRWLockExclusive(&lock);
    return status;
}

EXPORT DWORD WINAPI PssTestGetStats(struct test_stats *output, DWORD length) {
    if (!output) return ERROR_INVALID_PARAMETER;
    if (length < sizeof(*output)) return ERROR_BAD_LENGTH;
    memset(output, 0, sizeof(*output));
    output->capacity = MAX_SNAPSHOTS;
    AcquireSRWLockShared(&lock);
    for (int i = 0; i < MAX_SNAPSHOTS; ++i) {
        output->live += snapshots[i].state == 2;
        output->reserved += snapshots[i].state == 1;
        output->closing += snapshots[i].state == 3;
    }
    ReleaseSRWLockShared(&lock);
    return ERROR_SUCCESS;
}
