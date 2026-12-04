#include "audio_cache.h"
#include <cassert>
int main(){
 std::string id(64,'0');auto a=spaceport::audioCachePath(id);
 assert(a.size()==55&&a.size()+4<64&&a.rfind("/custom/",0)==0);
 id.back()='1';auto b=spaceport::audioCachePath(id);assert(a!=b);
 assert(spaceport::audioCachePath("../secret").empty());
 assert(spaceport::audioCachePath(std::string(64,'g')).empty());
}
