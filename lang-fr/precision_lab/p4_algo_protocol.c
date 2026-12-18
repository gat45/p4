#include "p4_algo_protocol.h"
#include <string.h>
/* Fixed bounded grammar. No guesses, code evaluation, or dynamic memory. */
static int space(unsigned char c){return c==' '||c=='\t';}
static int digit(unsigned char c){return c>='0'&&c<='9';}
static int alpha(unsigned char c){return (c>='a'&&c<='z')||(c>='A'&&c<='Z');}
static char lower(unsigned char c){return c>='A'&&c<='Z'?(char)(c+32):(char)c;}
typedef struct {char v[16];} token;
static int tokenize(const char *s,size_t n,token t[12]){
    size_t i=0;int k=0;
    if(!s||!n||n>96)return -1;
    while(i<n){
        unsigned char c=(unsigned char)s[i];size_t j=0;
        if(space(c)){i++;continue;}
        if(k==12)return -1;
        if(alpha(c)||digit(c)){
            int word=alpha(c);
            do{
                if(j>=sizeof(t[k].v)-1)return -1;
                t[k].v[j++]=lower((unsigned char)s[i++]);
            }while(i<n&&(word?(alpha((unsigned char)s[i])||digit((unsigned char)s[i])):digit((unsigned char)s[i])));
            if(!word&&i<n&&alpha((unsigned char)s[i]))return -1;
        }else if(c=='+'||c=='-'||c=='*'||c=='?'||c==','||c==':'){
            if((c=='+'||c=='-'||c=='*')&&((i&& !space((unsigned char)s[i-1])&&s[i-1]!=':')||i+1==n||!space((unsigned char)s[i+1])))return -1;
            t[k].v[j++]=(char)c;i++;
        }else return -1;
        t[k++].v[j]=0;
    }
    return k;
}
static int eq(const token *t,const char *s){return strcmp(t->v,s)==0;}
static int opid(const token *t){
    static const char *const names[6][5]={
        {"+","plus","somme","ajoute","addition"},
        {"-","moins","difference","soustrais","soustraction"},
        {"*","fois","produit","multiplie","multiplication"},
        {"min","minimum","pluspetit","lepluspetit",""},
        {"max","maximum","plusgrand","leplusgrand",""},
        {"xor","exclusif","ouexclusif","xorbinaire",""}};
    for(int i=0;i<6;i++)for(int j=0;j<5;j++)if(names[i][j][0]&&eq(t,names[i][j]))return i;
    return -1;
}
static int num(const token *t){
    const char *v=t->v;int x=0,n=0;
    while(*v){if(!digit((unsigned char)*v)||++n>2)return -1;x=10*x+*v++-'0';}
    return n?x:-1;
}
int p4_algo_parse(const char *text,size_t len,unsigned *op,int *a,int *b){
    token t[12];int n=tokenize(text,len,t),i=0,z,u,v;
    if(!op||!a||!b||n<0)return -1;
    if(n&&eq(&t[n-1],"?"))n--;
    if(n>0&&(eq(&t[0],"m4")||eq(&t[0],"mod4")||eq(&t[0],"reste4"))){
        i=1;if(i<n&&eq(&t[i],":"))i++;
    }else if(n>=2&&eq(&t[0],"modulo")&&eq(&t[1],"4")){
        i=2;if(i<n&&eq(&t[i],":"))i++;
    }else if(n>0&&(eq(&t[n-1],"mod4")||eq(&t[n-1],"m4")||eq(&t[n-1],"reste4"))){
        n--;
    }else if(n>=2&&eq(&t[n-2],"modulo")&&eq(&t[n-1],"4")){
        n-=2;
    }else return -1;
    if(n-i==5&&eq(&t[i+1],"de")&&eq(&t[i+3],"et")){
        z=opid(&t[i]);u=num(&t[i+2]);v=num(&t[i+4]);
    }else if(n-i==5&&eq(&t[i+1],"et")&&eq(&t[i+3],":")){
        u=num(&t[i]);v=num(&t[i+2]);z=opid(&t[i+4]);
    }else if(n-i==4&&eq(&t[i+2],",")){
        z=opid(&t[i]);u=num(&t[i+1]);v=num(&t[i+3]);
    }else if(n-i==3){
        z=opid(&t[i]);u=num(&t[i+1]);v=num(&t[i+2]);
        if(z<0){u=num(&t[i]);z=opid(&t[i+1]);v=num(&t[i+2]);}
    }else return -1;
    if(z<0||u<0||v<0)return -1;
    *op=(unsigned)z;*a=u;*b=v;return 0;
}
int p4_algo_execute(const char *text,size_t len,int *answer){
    unsigned op;int a,b;
    if(!answer||p4_algo_parse(text,len,&op,&a,&b))return -1;
    return p4_algo_mod4(op,a,b,answer);
}
