// CPU implementation of vector-of-four FP32 Welford rows in the pinned CUDA order.
// No reference tensors/state. Specialization: 256/512, affine or non-affine.
#include <cmath>
#include <cstddef>
struct Stat {float m,v,n;};
static inline Stat merge(Stat b,Stat a){
    float n=a.n+b.n;if(n==0.f)return {0,0,0};float inv=1.f/n,fa=a.n*inv,fb=b.n*inv,d=b.m-a.m;
    return {std::fma(fb,b.m,fa*a.m),std::fma((d*d)*a.n,fb,a.v+b.v),n};
}
extern "C" void row_math(const float*x,const float*g,const float*b,float*y,float*mean,float*rstd,int rows,int n,float eps){
    for(int row=0;row<rows;++row){const float*p=x+std::size_t(row)*n;float*o=y+std::size_t(row)*n;Stat z[128]{};int lanes=n/4;
        for(int i=0;i<lanes;++i){float m=0,v=0;for(int j=0;j<4;++j){float a=p[4*i+j],d=a-m;m=std::fma(d,1.f/(j+1),m);v=std::fma(d,a-m,v);}z[i]={m,v,4.f};}
        for(int w=0;w<lanes;w+=32)for(int h=16;h;h/=2)for(int i=0;i<h;++i)z[w+i]=merge(z[w+i],z[w+i+h]);
        for(int h=lanes/64;h;h/=2)for(int i=0;i<h;++i)z[32*i]=merge(z[32*i],z[32*(i+h)]);
        float inv=static_cast<float>(1.0/std::sqrt(static_cast<double>(z[0].v/n+eps)));mean[row]=z[0].m;rstd[row]=inv;
        for(int i=0;i<n;++i){float t=(p[i]-z[0].m)*inv;o[i]=g&&b?std::fma(g[i],t,b[i]):g?g[i]*t:b?t+b[i]:t;}
    }
}
