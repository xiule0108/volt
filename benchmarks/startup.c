// Parent-side elapsed time. Every observation includes a fresh exec, runtime
// initialization, the actual version query, output to a pipe and waitpid.
#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <spawn.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
extern char **environ;

static uint64_t nanos(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC_RAW, &t)) {
        perror("clock_gettime");
        exit(2);
    }
    return (uint64_t)t.tv_sec * 1000000000ULL + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    char *child[] = {argv[1], "--version", NULL};
    puts("sample,ns");
    for (int i = 0; i <= 100; ++i) {
        int p[2];
        if (pipe(p)) return 2;
        posix_spawn_file_actions_t actions;
        if (posix_spawn_file_actions_init(&actions) ||
            posix_spawn_file_actions_addclose(&actions, p[0]) ||
            posix_spawn_file_actions_adddup2(&actions, p[1], STDOUT_FILENO) ||
            posix_spawn_file_actions_addclose(&actions, p[1])) return 2;
        pid_t pid;
        int status;
        uint64_t start = nanos();
        int error = posix_spawn(&pid, child[0], &actions, NULL, child, environ);
        if (error) { fprintf(stderr, "%s\n", strerror(error)); return 2; }
        close(p[1]);
        if (waitpid(pid, &status, 0) != pid) return 2;
        uint64_t elapsed = nanos() - start;
        char output[256] = {0};
        ssize_t n = read(p[0], output, sizeof(output)-1);
        close(p[0]);
        posix_spawn_file_actions_destroy(&actions);
        if (n <= 0 || !WIFEXITED(status) || WEXITSTATUS(status) ||
            strcmp(output, "volt 0.2.0-rc6-preview\n")) return 1;
        printf("%d,%" PRIu64 "\n", i, elapsed);
    }
    return 0;
}
