/* SPDX-License-Identifier: GPL-3.0-or-later */
/* raye-speed-core: the same small workloads as one static program, built
 * once and run on every system, so that a difference comes from the kernel
 * and its settings and not from how a library was built.
 *
 *   raye-speed-core hackbench         seconds: 8 groups of 20+20 tasks, 500 rounds
 *   raye-speed-core pipe|mmap|fault   operations per second, one task per CPU
 *   raye-speed-core zstd|xz FILE      seconds to compress FILE in one thread
 */
#include <errno.h>
#include <fcntl.h>
#include <lzma.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <zstd.h>

enum { SECONDS = 4, GROUPS = 8, PAIRS = 20, ROUNDS = 500, MESSAGE = 100 };
#define MAPPING (16UL << 20)

static void fail(const char *what)
{
	perror(what);
	exit(1);
}

static double now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

static pid_t task(void)
{
	pid_t pid = fork();
	if (pid < 0)
		fail("fork");
	return pid;
}

static void all(int fd, char *buffer, size_t size, int writing)
{
	for (size_t done = 0; done < size;) {
		ssize_t n = writing ? write(fd, buffer + done, size - done) : read(fd, buffer + done, size - done);
		if (n <= 0 && errno != EINTR)
			fail(writing ? "write" : "read");
		done += n > 0 ? n : 0;
	}
}

/* every sender of a group writes to every receiver of it */
static void group(void)
{
	int fds[PAIRS][2];
	char message[MESSAGE] = { 0 };

	for (int i = 0; i < PAIRS; i++) {
		if (socketpair(AF_UNIX, SOCK_STREAM, 0, fds[i]))
			fail("socketpair");
		if (!task()) {
			for (int n = 0; n < PAIRS * ROUNDS / 20; n++)
				all(fds[i][0], message, MESSAGE, 0);
			_exit(0);
		}
	}
	for (int i = 0; i < PAIRS; i++)
		if (!task()) {
			for (int n = 0; n < ROUNDS / 20; n++)
				for (int to = 0; to < PAIRS; to++)
					all(fds[to][1], message, MESSAGE, 1);
			_exit(0);
		}
}

static void wait_all(void)
{
	int status;
	while (wait(&status) > 0)
		if (status)
			exit(1);
}

static double hackbench(void)
{
	double start = now();
	for (int repeat = 0; repeat < 20; repeat++) {
		for (int g = 0; g < GROUPS; g++)
			if (!task()) {
				group();
				wait_all();
				_exit(0);
			}
		wait_all();
	}
	return now() - start;
}

static uint64_t pipes(double end)
{
	int there[2], back[2];
	char c = 0;
	uint64_t count = 0;

	if (pipe(there) || pipe(back))
		fail("pipe");
	pid_t other = task();
	if (!other) {
		close(there[1]);
		while (read(there[0], &c, 1) == 1 && write(back[1], &c, 1) == 1)
			;
		_exit(0);
	}
	while ((count & 255) || now() < end) {
		all(there[1], &c, 1, 1);
		all(back[0], &c, 1, 0);
		count++;
	}
	close(there[1]);
	return count;
}

static uint64_t maps(double end, int touch)
{
	uint64_t count = 0;
	while (now() < end) {
		char *p = mmap(NULL, MAPPING, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
		if (p == MAP_FAILED)
			fail("mmap");
		/* fault: 4 KiB pages only, whatever the huge page setting */
		if (touch && madvise(p, MAPPING, MADV_NOHUGEPAGE) && errno != EINVAL)
			fail("madvise");
		for (size_t i = 0; i < MAPPING; i += 4096)
			p[i] = 1;
		munmap(p, MAPPING);
		count += touch ? MAPPING / 4096 : 1;
	}
	return count;
}

static double rate(const char *what)
{
	long cpus = sysconf(_SC_NPROCESSORS_ONLN);
	uint64_t *counts = mmap(NULL, cpus * sizeof *counts, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
	double start = now(), end = start + SECONDS;
	uint64_t total = 0;

	if (counts == MAP_FAILED)
		fail("mmap");
	signal(SIGPIPE, SIG_IGN);
	for (long i = 0; i < cpus; i++)
		if (!task()) {
			counts[i] = !strcmp(what, "pipe") ? pipes(end) : maps(end, !strcmp(what, "fault"));
			_exit(0);
		}
	wait_all();
	for (long i = 0; i < cpus; i++)
		total += counts[i];
	return total / (now() - start);
}

static double squeeze(const char *how, const char *path)
{
	struct stat st;
	int fd = open(path, O_RDONLY);
	if (fd < 0 || fstat(fd, &st))
		fail(path);
	uint8_t *in = mmap(NULL, st.st_size, PROT_READ, MAP_PRIVATE | MAP_POPULATE, fd, 0);
	int zstd = !strcmp(how, "zstd");
	size_t room = zstd ? ZSTD_compressBound(st.st_size) : lzma_stream_buffer_bound(st.st_size), used = 0;
	uint8_t *out = malloc(room);
	if (in == MAP_FAILED || !out)
		fail("memory");
	double start = now();
	if (zstd ? ZSTD_isError(ZSTD_compress(out, room, in, st.st_size, 3))
		 : lzma_easy_buffer_encode(1, LZMA_CHECK_CRC64, NULL, in, st.st_size, out, &used, room) != LZMA_OK)
		exit(1);
	return now() - start;
}

int main(int argc, char **argv)
{
	const char *what = argc > 1 ? argv[1] : "";
	if (argc == 2 && !strcmp(what, "hackbench"))
		printf("%.4f\n", hackbench());
	else if (argc == 2 && (!strcmp(what, "pipe") || !strcmp(what, "mmap") || !strcmp(what, "fault")))
		printf("%.1f\n", rate(what));
	else if (argc == 3 && (!strcmp(what, "zstd") || !strcmp(what, "xz")))
		printf("%.4f\n", squeeze(what, argv[2]));
	else {
		fputs("usage: raye-speed-core hackbench | pipe | mmap | fault | zstd FILE | xz FILE\n", stderr);
		return 2;
	}
	return 0;
}
