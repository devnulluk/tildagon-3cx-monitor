#pragma once
#include <cmath>
#include "engine.h"
namespace spaceport {
// Original short bell phrases, synthesized locally; no downloaded recordings.
inline float festiveBell(Cue cue,float time,bool repeat){
  if(cue==Cue::Silent)return 0;
  const float phrase=std::fmod(time,3.6f);
  if(phrase>1.8f||(!repeat&&time>.9f))return 0;
  static const float notes[][8]={
    {0,0,0,0,0,0,0,0},
    {659.25f,783.99f,987.77f,783.99f,880.f,659.25f,587.33f,659.25f},
    {783.99f,659.25f,783.99f,987.77f,783.99f,659.25f,587.33f,659.25f},
    {587.33f,739.99f,880.f,739.99f,659.25f,783.99f,987.77f,783.99f},
    {523.25f,659.25f,783.99f,1046.5f,783.99f,659.25f,587.33f,523.25f},
    {987.77f,1174.66f,1318.51f,1174.66f,987.77f,880.f,783.99f,987.77f},
    {659.25f,783.99f,987.77f,1174.66f,987.77f,783.99f,880.f,659.25f},
    {783.99f,987.77f,1174.66f,987.77f,783.99f,659.25f,587.33f,659.25f},
    {880.f,987.77f,880.f,987.77f,880.f,987.77f,880.f,987.77f}
  };
  const int step=std::min(7,int(phrase/.225f));
  const float within=std::fmod(phrase,.225f),f=notes[int(cue)][step];
  const float attack=std::min(1.f,within/.006f),decay=std::exp(-within*13.f)*std::min(1.f,(.225f-within)/.012f);
  const float angle=within*6.2831853f*f;
  return .68f*attack*decay*(std::sin(angle)+.28f*std::sin(angle*2.76f)+.12f*std::sin(angle*4.07f));
}
}
