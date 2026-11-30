#include <cmath>
#include <cstddef>
extern "C" {
float __nv_expf(float);float __nv_log1pf(float);float __nv_logf(float);float __nv_tanhf(float);
float sf_fabs_f(float a){return std::fabs(a);} float sf_fabs_ftz_f(float a){return std::fabs(a);}
float sf_ex2_approx_ftz_f(float a){return std::exp2(a);}
float sf_saturate_f(float a){return std::fmin(1.f,std::fmax(0.f,a));}float sf_saturate_ftz_f(float a){return sf_saturate_f(a);}
float sf_fma_rn_f(float a,float b,float c){return std::fma(a,b,c);}float sf_fma_rn_ftz_f(float a,float b,float c){return std::fma(a,b,c);}
float sf_fma_rm_f(float a,float b,float c){double x=double(a)*double(b)+double(c);float y=float(x);return double(y)>x?std::nextafter(y,-INFINITY):y;}float sf_fma_rm_ftz_f(float a,float b,float c){return sf_fma_rm_f(a,b,c);}
float sf_add_rz_f(float a,float b){double x=double(a)+double(b);float y=float(x);return std::abs(double(y))>std::abs(x)?std::nextafter(y,0.f):y;}float sf_add_rz_ftz_f(float a,float b){return sf_add_rz_f(a,b);}
// SM90 code generation for __sincosf: FMUL.RZ radians,0x3e22f983; MUFU.SIN/COS in turns.
static double turn(float a){double t=double(a)*0.15915493667125701904;float r=float(t);if (std::abs(double(r))>std::abs(t))r=std::nextafter(r,0.f);return double(r)*6.2831853071795864769;}
float walker_turn_sin(float a){return float(std::sin(turn(a)));}float walker_turn_cos(float a){return float(std::cos(turn(a)));}
void walk_math(int mode,const float*x,float*y,size_t n){
 for(size_t i=0;i<n;i++){float a=x[i];switch(mode){case 0:y[i]=__nv_expf(a);break;case 1:y[i]=__nv_logf(a);break;case 2:y[i]=__nv_tanhf(a);break;case 3:y[i]=a*__nv_tanhf(__nv_log1pf(__nv_expf(a)));break;}}
}
}
