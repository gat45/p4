#pragma once
#include <math.h>

// Angular motion of the centroid of firing cells in the camera's x,z plane.
typedef struct {
    float x,z,turn,burst;
    unsigned previous,age,population,growth;
} OrbFlow;

static inline void orb_flow(OrbFlow *f, float x, float z, unsigned spikes, unsigned n)
{
    if(n!=f->population) {
        f->x=f->z=0;
        f->previous=0;
        f->population=n;
    }
    f->burst *= .69f;
    if(spikes>f->previous)
        f->burst=fmaxf(f->burst,sqrtf((float)(spikes-f->previous)/spikes));
    f->previous=spikes;
    float r=sqrtf(x*x+z*z);
    if(r>0 && spikes) {
        x/=r;
        z/=r;
        float motion=f->x*z-f->z*x;
        f->turn=.76f*f->turn+.24f*motion;
        f->x=x;
        f->z=z;
        f->age=0;
    } else {
        f->turn*=.86f;
        if(++f->age>10) f->x=f->z=0;
    }
}
