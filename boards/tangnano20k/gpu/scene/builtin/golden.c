// Host-only differential oracle. Use the original scalar bins including
// its conservative visibility test and preserve the order of equal depths.
#include "../console.h"
#include <stdio.h>
#include <assert.h>
#define FAST
#define WIDE
#define PIPE
#define TRACE_GPU
#include "../render.h"
static int8_t positions[65536];
static uint8_t data[262145];
static unsigned lists[SCRATCH_SLOTS * STRIDE];
int main(void) {
    FILE *f = fopen("castle.pack", "rb");
    assert(f);
    int n = fread(data, 1, sizeof data, f);
    fclose(f);
    assert(validate(data, n, positions));
    Batch batch = {.lists=lists};
    FILE *out = fopen("expected.hex","w");
    for (int v = 0; v < 8; v++) {
        unsigned draws = render(data, positions, v, &batch);
        assert(!batch.overflow);
        fprintf(out,"%x\n",draws);
        for (int t = 0; t < TILES; t++) {
            unsigned count = batch.counts[t];
            fprintf(out,"%x\n",count);
            for (unsigned j=0; j<count; j++)
                for (int k=0; k<20; k++) {
                    int bits = k==0 ? 5 : k==1 ? 32 : k<11 ? 23 : k<14 ? 16 : 13;
                    fprintf(out,"%x\n",batch.base[t][j*STRIDE+k] & (0xffffffffu >> (32-bits)));
                }
        }
    }
    fclose(out);
    out = fopen("vertices.hex","w");
    int pos = 0;
    for (unsigned m=0; m<word(data+12); m++) {
        Bytes e=data+16+m*24;
        unsigned len=word(data+word(e)+80);
        for (unsigned i=0; i<len; i++) {
            Vertex p[3];
            for (int j=0;j<3;j++) {
                p[j].x=positions[pos++]; p[j].y=positions[pos++]; p[j].z=positions[pos++];
            }
            unsigned flags=word(e+8) | (material(p)<<3) | ((data[word(e)+84+48+i*50]&1)<<5);
            for (int j=0;j<3;j++)
                fprintf(out,"%02x%02x%02x%02x\n",flags,(uint8_t)p[j].z,(uint8_t)p[j].y,(uint8_t)p[j].x);
        }
    }
    assert(pos==1407*9);
    fclose(out);
}
