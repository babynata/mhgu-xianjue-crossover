/* Minimal declarations for this x86-64 Windows test DLL. No vendor header or
 * library is patched. Width/layout assertions are checked by the target compiler.
 */
#ifndef SNAPSHOT_POC_WIN_ABI_H
#define SNAPSHOT_POC_WIN_ABI_H
#include <stddef.h>
#include <stdint.h>
typedef void *HANDLE;
typedef unsigned long DWORD;
typedef int BOOL;
typedef unsigned short WCHAR;
typedef unsigned char BYTE;
typedef size_t SIZE_T;
typedef struct { void *pointer; } SRWLOCK;
#define WINAPI __stdcall
#define SRWLOCK_INIT {0}
#define FALSE 0
#define ERROR_SUCCESS 0
#define ERROR_ACCESS_DENIED 5
#define ERROR_INVALID_HANDLE 6
#define ERROR_NOT_ENOUGH_MEMORY 8
#define ERROR_INVALID_DATA 13
#define ERROR_NOT_READY 21
#define ERROR_BAD_LENGTH 24
#define ERROR_NOT_SUPPORTED 50
#define ERROR_INVALID_PARAMETER 87
#define ERROR_BUSY 170
#define ERROR_PARTIAL_COPY 299
#define ERROR_NOT_FOUND 1168
#define STILL_ACTIVE 259
#define PROCESS_TERMINATE 0x0001
#define PROCESS_VM_READ 0x0010
#define PROCESS_QUERY_INFORMATION 0x0400
#define PROCESS_QUERY_LIMITED_INFORMATION 0x1000
#define SYNCHRONIZE 0x00100000
#define IMPORT __declspec(dllimport)
IMPORT DWORD WINAPI GetLastError(void);
IMPORT DWORD WINAPI GetProcessId(HANDLE);
IMPORT DWORD WINAPI GetCurrentProcessId(void);
IMPORT BOOL WINAPI GetExitCodeProcess(HANDLE, DWORD *);
IMPORT HANDLE WINAPI OpenProcess(DWORD, BOOL, DWORD);
IMPORT BOOL WINAPI CloseHandle(HANDLE);
IMPORT BOOL WINAPI ReadProcessMemory(HANDLE, const void *, void *, SIZE_T, SIZE_T *);
IMPORT BOOL WINAPI CallNamedPipeW(const WCHAR *, void *, DWORD, void *, DWORD, DWORD *, DWORD);
IMPORT void WINAPI AcquireSRWLockExclusive(SRWLOCK *);
IMPORT void WINAPI ReleaseSRWLockExclusive(SRWLOCK *);
IMPORT void WINAPI AcquireSRWLockShared(SRWLOCK *);
IMPORT void WINAPI ReleaseSRWLockShared(SRWLOCK *);
IMPORT HANDLE WINAPI CreateFileW(const WCHAR *, DWORD, DWORD, void *, DWORD, DWORD, HANDLE);
IMPORT BOOL WINAPI SetNamedPipeHandleState(HANDLE, DWORD *, DWORD *, DWORD *);
IMPORT BOOL WINAPI ReadFile(HANDLE, void *, DWORD, DWORD *, void *);
IMPORT BOOL WINAPI WriteFile(HANDLE, const void *, DWORD, DWORD *, void *);
IMPORT uint64_t WINAPI GetTickCount64(void);
IMPORT void WINAPI Sleep(DWORD);
void *memcpy(void *, const void *, size_t);
void *memset(void *, int, size_t);
int memcmp(const void *, const void *, size_t);
_Static_assert(sizeof(DWORD) == 4, "Windows DWORD must be 32-bit");
_Static_assert(sizeof(WCHAR) == 2, "Windows WCHAR must be 16-bit");
_Static_assert(sizeof(HANDLE) == 8, "This facade is x86-64 only");
#endif
