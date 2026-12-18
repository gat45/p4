/* Bounded deterministic typed arithmetic tool. Not a natural-language parser. */
#include <stdint.h>
int p4_algo_mod4(unsigned op,int a,int b,int *result){
    if(!result||op>5u||a<0||a>99||b<0||b>99)return -1;
    int v=0;
    switch(op){
        case 0:v=a+b;break;case 1:v=a-b;break;case 2:v=a*b;break;
        case 3:v=a<b?a:b;break;case 4:v=a>b?a:b;break;case 5:v=a^b;break;
        default:return -1;
    }
    *result=((v%4)+4)%4;return 0;
}
