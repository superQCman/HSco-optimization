// Private set-associative data caches, LRU on observed 64-byte line demands.
#include <algorithm>
#include <array>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <vector>
using U = std::uint64_t;
struct Cache {
    int ways, sets;
    std::vector<U> tags, age;
    U clock = 0;
    Cache(int kib,int a): ways(a),sets(kib*1024/64/a),tags(sets*a,~U(0)),age(sets*a) {}
    bool touch(U line) {
        int start=(line%sets)*ways, victim=start;
        for (int i=start;i<start+ways;i++) {
            if(tags[i]==line){age[i]=++clock;return true;}
            if(age[i]<age[victim])victim=i;
        }
        tags[victim]=line;age[victim]=++clock;return false;
    }
};
struct Access { int key,off,store; };
int main(int argc,char**argv) {
    if(argc!=3) return 2;
    std::ifstream f(argv[1]), cases(argv[2]);
    std::vector<Access> stream[2];
    int kind; Access a;
    while(f>>kind>>a.key>>a.off>>a.store)stream[kind].push_back(a);
    if(!f.eof() || stream[0].empty() || stream[1].empty()) return 3;
    Cache l1(32,8),l2(1024,16),ll(4096,16);
    std::string id; int n;
    std::array<U,9> base{};
    while(cases>>id>>kind>>n) {
        for(auto&v:base)if(!(cases>>v))return 4;
        std::array<U,8> counts{};
        for(int rep=0;rep<4;rep++)for(int row=0;row<n;row++) {
            auto pos=base;
            int width=kind ? 512 : 101;
            pos[0]+=row*width*4;pos[3]+=row*width*4;
            pos[4]+=row*4;pos[5]+=row*4;
            for(auto e:stream[kind]){
                U line=(pos[e.key]+e.off)/64;
                int level=0;
                if(!l1.touch(line)){level=1;if(!l2.touch(line)){level=2;if(!ll.touch(line))level=3;}}
                if(rep>=2)++counts[4*e.store+level];
            }
        }
        std::cout<<id;
        for(auto v:counts)std::cout<<" "<<v;
        std::cout<<"\n";
    }
    return cases.eof()?0:5;
}
