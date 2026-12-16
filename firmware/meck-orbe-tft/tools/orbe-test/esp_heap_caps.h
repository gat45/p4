#include <stddef.h>
enum { MALLOC_CAP_INTERNAL=1, MALLOC_CAP_8BIT=2, MALLOC_CAP_SPIRAM=4, MALLOC_CAP_DMA=8 };
void *heap_caps_calloc(size_t,size_t,unsigned);
size_t heap_caps_get_free_size(unsigned);
size_t heap_caps_get_total_size(unsigned);
size_t heap_caps_get_largest_free_block(unsigned);
