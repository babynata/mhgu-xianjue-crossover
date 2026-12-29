/* Native launcher: set module lookup paths after CrossOver initializes Wine.
 * Only the explicit Unix-call test extension is added to this new process.
 * No file, registry, security setting or existing process is modified.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc < 5 || strcmp(argv[1], "--unix-call")) {
        fprintf(stderr, "usage: bridge_exec --unix-call module-directory wine-loader [arguments...]\n");
        return 2;
    }
    if (!getenv("SNAP_POC_DIRECTORY") || !getenv("SNAP_POC_ROLE")) {
        fprintf(stderr, "test session environment is required\n");
        return 3;
    }
    const char *old = getenv("WINEDLLPATH");
    size_t length = strlen(argv[2]) + (old ? strlen(old) : 0) + 2;
    char *paths = malloc(length);
    if (!paths) return 6;
    snprintf(paths, length, "%s:%s", argv[2], old ? old : "");
    if (setenv("WINEDLLPATH", paths, 1) || setenv("WINEDLLOVERRIDES", "snapshot_bridge=b;capture_bridge=b;version=n,b", 1)) return 4;
    execv(argv[3], argv + 3);
    perror("execv");
    return 5;
}
