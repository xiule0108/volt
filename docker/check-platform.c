/* Exercise instructions and system calls in the actual amd64 process. */
#include <immintrin.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/utsname.h>
#include <unistd.h>

static volatile int32_t inputs[8] = {1, -2, 3, 4, -5, 6, 7, 8};
static volatile double a = 0x1.0000002p0, b = 0x1.ffffffcp-1;

int main(void) {
    struct utsname u;
    if (uname(&u) || strcmp(u.machine, "x86_64")) return 1;
    printf("machine=%s kernel=%s page_size=%ld\n", u.machine, u.release, sysconf(_SC_PAGESIZE));
    void *page = mmap(NULL, 4096, PROT_READ | PROT_WRITE,
                      MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (page == MAP_FAILED) return 2;
    __m256i x = _mm256_loadu_si256((const __m256i *) inputs);
    _mm256_storeu_si256(page, _mm256_mullo_epi32(x, x));
    for (int i = 0; i < 8; i++) {
        if (((int32_t *)page)[i] != inputs[i] * inputs[i]) return 3;
    }
    if (munmap(page, 4096)) return 4;
    const double f = _mm_cvtsd_f64(_mm_fmsub_sd(_mm_set_sd(a), _mm_set_sd(b), _mm_set_sd(1.0)));
    printf("fma=%a\n", f);
    if (f != -0x1p-54) return 5;
    puts("AVX2 FMA mmap munmap ok");
    return 0;
}
