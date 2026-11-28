/* Forward desktop launches and optional file arguments to the portable launcher. */
#include <limits.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    char path[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", path, sizeof(path) - 1);
    if (n < 0 || n >= sizeof(path) - 1) return 1;
    path[n] = '\0';
    char *name = strrchr(path, '/');
    if (!name || (size_t)(name - path) + sizeof("/fieldwork.sh") > sizeof(path)) return 1;
    strcpy(name, "/fieldwork.sh");
    char **args = calloc((size_t)argc + 2, sizeof(*args));
    if (!args) return 1;
    args[0] = "/bin/sh";
    args[1] = path;
    for (int i = 1; i < argc; ++i) args[i+1] = argv[i];
    execv(args[0], args);
    perror("fieldwork launcher");
    return 1;
}
