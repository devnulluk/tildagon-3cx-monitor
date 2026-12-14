#include "announcement_gate.h"
#include <cassert>
using namespace spaceport;
int main(){
 AnnouncementGate gate;Presentation p;p.id="call:1";p.view=View::Ringing;p.cue=Cue::Direct;p.announcementId=std::string(64,'a');
 assert(!gate.choose(p,false,true));assert(!gate.choose(p,true,false));assert(gate.choose(p,true,true));
 gate.finish(p.id);assert(!gate.choose(p,true,true));
 p.id="call:2";assert(gate.choose(p,true,true));
 p.cue=Cue::Silent;assert(!gate.choose(p,true,true));
 p.cue=Cue::Direct;p.view=View::Call;assert(!gate.choose(p,true,true));
 p.view=View::Offline;assert(!gate.choose(p,true,true));
}
