#pragma once
#include "engine.h"
namespace spaceport {
class AnnouncementGate {
  std::vector<std::string> played;
 public:
  bool choose(const Presentation& p,bool allowed,bool cached)const {
    return allowed&&cached&&p.view==View::Ringing&&p.cue!=Cue::Silent&&
      !p.announcementId.empty()&&std::find(played.begin(),played.end(),p.id)==played.end();
  }
  void finish(const std::string& id) {
    if(std::find(played.begin(),played.end(),id)==played.end())played.push_back(id);
    if(played.size()>64)played.erase(played.begin());
  }
};
}
