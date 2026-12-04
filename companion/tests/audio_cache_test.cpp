#include "audio_cache.h"
#include <cassert>
int main(){
 std::string id(64,'0');auto a=spaceport::audioCachePath(id);
 assert(a.size()==47&&9+a.size()+4<64&&a.rfind("/r/",0)==0);
 assert(a.find('/',3)==24&&a.size()-a.find_last_of('/')-1+4<32);
 id.back()='1';auto b=spaceport::audioCachePath(id);assert(a!=b);
 assert(spaceport::audioCachePath("../secret").empty());
 assert(spaceport::audioCachePath(std::string(64,'g')).empty());
}
