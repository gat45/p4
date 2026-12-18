#ifndef P4_ALGO_PROTOCOL_H
#define P4_ALGO_PROTOCOL_H
#include <stddef.h>
/* ASCII bounded protocol, full input consumed; 0 success, -1 reject.
 * Operands 0..99, modulo 4 only. Outputs unchanged on rejection. */
int p4_algo_mod4(unsigned op,int a,int b,int *result);
int p4_algo_parse(const char *text,size_t len,unsigned *op,int *a,int *b);
int p4_algo_execute(const char *text,size_t len,int *answer);
#endif
