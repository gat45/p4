#include "esp_heap_caps.h"
#include <stdlib.h>
#include <stdint.h>
static int fail_alloc, fragmented, checks_left=-1;
void host_set_heap(int fail,int frag,int checks){fail_alloc=fail;fragmented=frag;checks_left=checks;}
void *heap_caps_calloc(size_t n,size_t sz,unsigned caps){(void)caps;return fail_alloc?NULL:calloc(n,sz);}
void heap_caps_free(void *p){free(p);}
size_t heap_caps_get_free_size(unsigned caps){
    if(caps&MALLOC_CAP_INTERNAL){if(checks_left==0)return 0;if(checks_left>0)--checks_left;}
    return 1024*1024;
}
size_t heap_caps_get_largest_free_block(unsigned caps){return fragmented && (caps&MALLOC_CAP_INTERNAL)?4096:1024*1024;}
