// Keep runtime paths relative to the installing account, independent of cwd and PATH.
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

int main(int argc, char **argv) {
    char root[PATH_MAX], python[PATH_MAX];
    const char *home = getenv("HOME");
    if (!home || snprintf(root, sizeof root, "%s/.local/share/zems", home) >= PATH_MAX ||
        snprintf(python, sizeof python, "%s/.venv/bin/python", root) >= PATH_MAX ||
        setenv("ZEMS_ROOT", root, 1)) return 1;
    char **args = calloc(argc + 4, sizeof *args);
    if (!args) return 1;
    args[0] = python;
    args[1] = "-I";
    args[2] = "-m";
    args[3] = "zems.cli";
    for (int i = 1; i < argc; ++i) args[i + 3] = argv[i];
    execv(python, args);
    perror(python);
    return 1;
}
