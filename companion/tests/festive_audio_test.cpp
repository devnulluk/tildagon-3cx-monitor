#include "festive_audio.h"
#include "festive_pcm.h"
#include <cassert>
#include <cstdio>
using namespace spaceport;
int main(int argc,char** argv){
  for(int c=0;c<=8;c++)for(int i=0;i<80000;i+=19){
    float v=festiveBell(Cue(c),i/22050.f,true);
    assert(std::isfinite(v)&&std::fabs(v)<1.1f);
  }
  assert(festiveBell(Cue::Silent,.1f,true)==0);
  assert(festiveBell(Cue::Direct,2.f,true)==0);
  assert(festiveBell(Cue::Direct,1.f,false)==0);
  for(int cue=1;cue<=8;cue++)for(int note=1;note<=8;note++)assert(std::fabs(festiveBell(Cue(cue),note*.225f-.00001f,true))<.001f);
  for(int cue=1;cue<=8;cue++)for(int i=0;i<79380;i+=19)assert(std::fabs(cachedBell(cue,i)/24000.f-festiveBell(Cue(cue),i/22050.f,true))<.03f);
  if(argc>1){
    FILE* out=std::fopen(argv[1],"wb");assert(out);
    const uint32_t count=22050*9,bytes=count*2;
    auto u16=[&](uint16_t x){std::fputc(x&255,out);std::fputc(x>>8,out);};
    auto u32=[&](uint32_t x){u16(x&65535);u16(x>>16);};
    std::fwrite("RIFF",1,4,out);u32(36+bytes);std::fwrite("WAVEfmt ",1,8,out);
    u32(16);u16(1);u16(1);u32(22050);u32(44100);u16(2);u16(16);std::fwrite("data",1,4,out);u32(bytes);
    Cue cues[]={Cue::Direct,Cue::Internal,Cue::Queue,Cue::Partner};
    for(uint32_t i=0;i<count;i++){
      float t=i/22050.f;int part=std::min(3,int(t/2.25f));
      u16(int16_t(festiveBell(cues[part],std::fmod(t,2.25f),true)*12000*.25f));
    }
    std::fclose(out);
  }
}
