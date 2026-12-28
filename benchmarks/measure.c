// On Linux wait4's maxrss includes pre-exec pages. Use a small native parent
// instead of a process with an interpreter heap when measuring peak RSS.
#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <spawn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
extern char **environ;

static uint64_t now(void) {
    struct timespec stamp;
    if (clock_gettime(CLOCK_MONOTONIC, &stamp)) { perror("clock_gettime"); exit(2); }
    return (uint64_t)stamp.tv_sec * 1000000000u + (uint64_t)stamp.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc < 2 || argv[1][0] != '/') return 2;
    struct rusage usage;
    pid_t pid, end;
    int status;
    uint64_t start = now();
    int error = posix_spawn(&pid, argv[1], NULL, NULL, argv+1, environ);
    if (error) { errno = error; perror("posix_spawn"); return 2; }
    do { end = wait4(pid, &status, 0, &usage); } while (end < 0 && errno == EINTR);
    if (end != pid || !WIFEXITED(status) || WEXITSTATUS(status) != 0) return 1;
    uint64_t elapsed = now() - start;
    fprintf(stderr, "process %" PRIu64 " %ld\n", elapsed, usage.ru_maxrss);
    return 0;
}
