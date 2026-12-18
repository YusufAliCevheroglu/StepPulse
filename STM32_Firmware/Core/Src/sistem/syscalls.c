/* newlib için minimal sistem çağrıları (dosya sistemi yok) */
#include <sys/stat.h>
#include <errno.h>
#include <stdint.h>

extern char end;            /* linker: heap başlangıcı */
extern char _estack;
static char *heap_ptr = 0;

void *_sbrk(int incr)
{
    if (!heap_ptr) heap_ptr = &end;
    char *prev = heap_ptr;
    if ((uintptr_t)(heap_ptr + incr) > (uintptr_t)&_estack - 0x1000u) { errno = ENOMEM; return (void *)-1; }
    heap_ptr += incr;
    return prev;
}
int _close(int f)                  { (void)f; return -1; }
int _fstat(int f, struct stat *s)  { (void)f; s->st_mode = S_IFCHR; return 0; }
int _isatty(int f)                 { (void)f; return 1; }
int _lseek(int f, int p, int d)    { (void)f; (void)p; (void)d; return 0; }
int _read(int f, char *p, int n)   { (void)f; (void)p; (void)n; return 0; }
int _write(int f, char *p, int n)  { (void)f; (void)p; return n; }
int _getpid(void)                  { return 1; }
int _kill(int p, int s)            { (void)p; (void)s; errno = EINVAL; return -1; }
void _exit(int s)                  { (void)s; for (;;) {} }
