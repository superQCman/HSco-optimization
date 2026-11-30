/* Native CPU-only development GEMM external responder. Not a timing model. */
#include <stddef.h>
void mailbox_gemm(const float* x,const float* w,const float* b,float* y,unsigned m,unsigned n,unsigned k) {
    for(unsigned i=0;i<m;i++) {
        // Block N for the vectorized non-transposed accumulation. W is [N,K] at entry.
        for(unsigned j0=0;j0<n;j0+=16) {
            double acc[16]={0};
            unsigned width=n-j0<16?n-j0:16;
            for(unsigned p=0;p<k;p++) {
                double a=x[(size_t)i*k+p];
                for(unsigned jj=0;jj<width;jj++) acc[jj]+=a*w[(size_t)(j0+jj)*k+p];
            }
            for(unsigned jj=0;jj<width;jj++)y[(size_t)i*n+j0+jj]=(float)(acc[jj]+b[j0+jj]);
        }
    }
}
