void transformer_step(int tok, float *logits_out) {
    float x[TR_D];
    for (int i=0;i<TR_D;i++)
        x[i] = (float)TR_WTE[tok*TR_D+i]*TR_WTE_SCALE[tok] + (float)TR_WPE[curpos*TR_D+i]*TR_WPE_SCALE[curpos];
    for (int l=0;l<TR_L;l++){
        /* ln1 */
        float xr[TR_D]; memcpy(xr,x,sizeof(x));
        layernorm(xr, LN1G[l], SLN1G[l], LN1B[l], SLN1B[l]);
        float q[TR_D],k[TR_D],v[TR_D];
        for (int o=0;o<TR_D;o++){ float acc=0; for (int i=0;i<TR_D;i++) acc += xr[i]*(float)WQ[l][i*TR_D+o]*SQ[l][i]; q[o]=acc; }
        for (int o=0;o<TR_D;o++){ float acc=0; for (int i=0;i<TR_D;i++) acc += xr[i]*(float)WK[l][i*TR_D+o]*SK[l][i]; k[o]=acc; }
        for (int o=0;o<TR_D;o++){ float acc=0; for (int i=0;i<TR_D;i++) acc += xr[i]*(float)WV[l][i*TR_D+o]*SV[l][i]; v[o]=acc; }
        /* store kv */
        for (int i=0;i<TR_D;i++){ Kc[l][curpos][i]=k[i]; Vc[l][curpos][i]=v[i]; }
        /* attention per head */
        float attn[TR_D]; memset(attn,0,sizeof(attn));
        for (int h=0;h<TR_H;h++){
            int off=h*TR_HD;
            /* scores over positions 0..curpos */
            float scores[TR_T];
            for (int t=0;t<=curpos;t++){
                float acc=0.0f;
                for (int i=0;i<TR_HD;i++) acc += q[off+i]*Kc[l][t][off+i];
                scores[t]=acc/sqrtf((float)TR_HD);
            }
            /* softmax */
            float mx=scores[0];
            for (int t=1;t<=curpos;t++) if (scores[t]>mx) mx=scores[t];
            float ex[TR_T],sum=0;
            for (int t=0;t<=curpos;t++){ ex[t]=expf(scores[t]-mx); sum+=ex[t]; }
            for (int t=0;t<=curpos;t++) ex[t]/=sum;
            /* attnh */
            float ah[TR_HD]; memset(ah,0,sizeof(ah));
            for (int t=0;t<=curpos;t++)
                for (int i=0;i<TR_HD;i++) ah[i]+=ex[t]*Vc[l][t][off+i];
            for (int i=0;i<TR_HD;i++) attn[off+i]=ah[i];
        }
        float attnout[TR_D];
        for (int o=0;o<TR_D;o++){ float acc=0; for (int j=0;j<TR_D;j++) acc += attn[j]*(float)WO[l][j*TR_D+o]*SO[l][j]; attnout[o]=acc; }
        /* residual x1 = x + attnout */
        float x1[TR_D];
        for (int i=0;i<TR_D;i++) x1[i]=x[i]+attnout[i];
        /* ln2 */
        float x2r[TR_D]; memcpy(x2r,x1,sizeof(x1));
        layernorm(x2r, LN2G[l], SLN2G[l], LN2B[l], SLN2B[l]);
        float a[TR_F];
        for (int o=0;o<TR_F;o++){
            float acc=(float)B1[l][o]*SB1[l][0];
            for (int j=0;j<TR_D;j++) acc += x2r[j]*(float)W1[l][j*TR_F+o]*S1[l][j];
            a[o]=acc;
        }
        float r[TR_F];
        for (int i=0;i<TR_F;i++) r[i] = a[i]>0 ? a[i] : 0.0f;
        float y[TR_D];
        for (int o=0;o<TR_D;o++){
            float acc=(float)B2[l][o]*SB2[l][0];
            for (int j=0;j<TR_F;j++) acc += r[j]*(float)W2[l][j*TR_D+o]*S2[l][j];
            y[o]=acc;
        }
        /* residual */
        for (int i=0;i<TR_D;i++) x[i]=x1[i]+y[i];
    }
    /* final ln */
    float xf[TR_D]; memcpy(xf,x,sizeof(x));
    // layernorm with LNFG/LNFB (scalars? they are arrays size d)
    float mean=0,var=0;
    for (int i=0;i<TR_D;i++) mean+=xf[i];
    mean/=TR_D;
    for (int i=0;i<TR_D;i++){ float dv=xf[i]-mean; var+=dv*dv; }
    var/=TR_D;
    float inv=1.0f/sqrtf(var+1e-5f);
    for (int i=0;i<TR_D;i++){
        float g=(float)TR_LNFG[i]*TR_LNFG_SCALE;
        float b=(float)TR_LNFB[i]*TR_LNFB_SCALE;
        xf[i]=((xf[i]-mean)*inv)*g + b;
    }
    /* logits = xf @ wte.T  (tied) : out[v] = sum_i xf[i] * wte[v*TR_D+i]*scale[v] */
    for (int v=0;v<TR_VOCAB;v++){
        float s=TR_WTE_SCALE[v];
        float acc=0.0f;
        for (int i=0;i<TR_D;i++) acc += xf[i] * (float)TR_WTE[v*TR_D+i]*s;
        logits_out[v]=acc;
    }
    curpos++;
}
