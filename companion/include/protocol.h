#pragma once
#include <ArduinoJson.h>
#include "engine.h"
namespace spaceport {
inline Snapshot parseState(JsonDocument& j,uint32_t now,const std::string& partnerNumber="",const std::string& partnerName="Partner",const std::string& partnerSurname="") {
  Snapshot s;s.received=now;
  const double age=j["age_seconds"]|99999.0;
  s.feedLive=j["own"].is<JsonObject>()&&j["team"].is<JsonArray>()&&j["version"]==1&&!j["demo"].as<bool>();
  s.live=s.feedLive&&j["connected"]==true&&std::isfinite(age)&&age>=0&&age<5;
  s.sourceAgeMs=uint32_t(std::min(99999.0,std::max(0.0,age))*1000);
  JsonObject profile=j["partner_profile"].as<JsonObject>();
  const bool profilePresent=!profile.isNull();
  const std::string animation=profile["animation"]|"",ringtone=profile["ringtone"]|"";
  const int partnerVolume=profile["volume"]|-99;
  const bool profileValid=profilePresent&&profile["revision"].is<int>()&&profile["revision"].as<int>()>=0
    &&profile["name"].is<const char*>()&&profile["surname"].is<const char*>()
    &&(animation=="bunny"||animation=="hearts"||animation=="standard")
    &&(ringtone=="partner"||ringtone=="priority"||ringtone=="direct"||ringtone=="silent")
    &&profile["volume"].is<int>()&&partnerVolume>=-1&&partnerVolume<=75;
  if(profileValid)s.partnerRevision=profile["revision"].as<int>();
  for(JsonObject c:j["own"]["calls"].as<JsonArray>()) {
    if(s.calls.size()>=8)break;
    Call v;v.id=ascii(c["id"]|"",64);if(v.id.empty())continue;
    v.state=ascii(c["state"]|"",16);v.name=ascii(c["peer_name"]|"",80);v.number=ascii(c["peer_number"]|"",40);
    v.ringtoneId=ascii(c["ringtone_id"]|"",64);if(v.ringtoneId!="silent"&&(v.ringtoneId.size()!=64||v.ringtoneId.find_first_not_of("0123456789abcdef")!=std::string::npos))v.ringtoneId.clear();
    v.announcementId=ascii(c["announcement_id"]|"",64);
    if(v.announcementId.size()!=64||v.announcementId.find_first_not_of("0123456789abcdef")!=std::string::npos)v.announcementId.clear();
    v.announcementVolume=std::max(0,std::min(75,c["announcement_volume"]|45));
    v.logoId=ascii(c["logo_id"]|"",64);v.kind=ascii(c["kind"]|"",20);v.priority=c["priority"]==true;v.incoming=c["direction"]=="inbound";
    // Empty queue fields are common: select the first nonempty route explicitly.
    for(const char *field:{"queue_name","queue_number","ring_group_name","ring_group_number","ddi_name","ddi"}) {
      std::string route=ascii(c[field]|"",60);if(!route.empty()){v.route=route;break;}
    }
    v.partner=profilePresent?(profileValid&&c["partner"]==true):!partnerNumber.empty()&&normalize(v.number)==normalize(partnerNumber.c_str());
    if(v.partner&&profileValid){
      v.partnerDisplay=animation!="standard";v.partnerVolume=partnerVolume;
      v.partnerCue=ringtone=="silent"?Cue::Silent:ringtone=="priority"?Cue::Priority:ringtone=="direct"?Cue::Direct:Cue::Partner;
      v.name=ascii(profile["name"]|"Partner",40);std::string surname=ascii(profile["surname"]|"",60);
      if(!surname.empty()){if(v.partnerDisplay)v.route=surname;else v.name+=" "+surname;}
    }else if(v.partner){v.name=partnerName.c_str();if(!partnerSurname.empty())v.route=partnerSurname.c_str();}
    s.calls.push_back(v);
  }
  for(JsonVariant id:j["ringtone_assets"].as<JsonArray>()){
    std::string value=id.is<const char*>()?id.as<const char*>():"";
    if(s.ringtoneIds.size()<10&&value.size()==64&&value.find_first_not_of("0123456789abcdef")==std::string::npos)s.ringtoneIds.push_back(value);
  }
  s.announcementPreview=ascii(j["announcement_preview"]|"",64);
  if(s.announcementPreview.size()!=64||s.announcementPreview.find_first_not_of("0123456789abcdef")!=std::string::npos)s.announcementPreview.clear();
  for(JsonVariant id:j["announcement_assets"].as<JsonArray>()){
    std::string value=id.is<const char*>()?id.as<const char*>():"";
    if(s.announcementIds.size()<4&&value.size()==64&&value.find_first_not_of("0123456789abcdef")==std::string::npos)s.announcementIds.push_back(value);
  }
  for(JsonObject n:j["notifications"].as<JsonArray>()) {
    if(s.notices.size()>=16)break;
    double ageN=n["age_seconds"]|99999.0;int ttl=n["ttl_seconds"]|0;
    if(!std::isfinite(ageN)||ageN<0||ttl<1||ttl>86400||ageN>=ttl)continue;
    Notice v;v.id=ascii(n["id"]|"",64);if(v.id.empty())continue;
    v.title=ascii(n["title"]|"Notification",80);v.body=ascii(n["body"]|"",320);v.type=ascii(n["type"]|"info",12);
    v.priority=std::max(1,std::min(5,n["priority"]|3));v.progress=n["progress"].is<int>()?std::max(0,std::min(100,n["progress"].as<int>())):-1;
    v.remainingMs=uint32_t((ttl-ageN)*1000);s.notices.push_back(v);
  }
  for(JsonObject m:j["team"].as<JsonArray>()) {
    if(s.team.size()>=4)break;
    Team t;t.initials=ascii(m["name"]|"?",4);t.state=ascii(m["state"]|"unknown",12);
    for(JsonObject c:m["calls"].as<JsonArray>()){t.peer=c["kind"]=="internal"?ascii(c["peer_first_name"]|"",20):"External";break;}
    s.team.push_back(t);
  }
  JsonObject w=j["weather"].as<JsonObject>();
  s.weather=w["available"]==true && !w["stale"].as<bool>();
  s.temperature=w["current"]["temperature_c"]|0.0f;s.condition=ascii(w["current"]["condition"]|"Weather unavailable",35);
  JsonObject rain=w["rain_next_hour"].as<JsonObject>();
  std::string status=rain["status"]|"unknown";
  s.rain=status=="dry_likely"?"Dry next hour":status=="rain_likely"?"Rain in next hour":"Rain forecast uncertain";
  s.calendarEnabled=j["calendar"]["enabled"]==true;
  s.calendarAvailable=j["calendar"]["available"]==true&&!j["calendar"]["stale"].as<bool>();
  if(s.calendarAvailable)for(JsonObject e:j["calendar"]["events"].as<JsonArray>()){
    if(s.calendar.size()>=32)break;
    CalendarEvent event;event.title=ascii(e["title"]|"Busy",100);
    event.start=e["start"]|int64_t(0);event.end=e["end"]|int64_t(0);event.allDay=e["all_day"]==true;
    if(event.start>0&&event.end>event.start)s.calendar.push_back(event);
  }
  if(j["photo_frame"]["enabled"]==true)for(JsonObject photo:j["photo_frame"]["photos"].as<JsonArray>()){
    if(s.photoIds.size()>=24)break;
    std::string id=photo["id"]|"";
    if(id.size()==64&&std::all_of(id.begin(),id.end(),[](char c){return (c>='0'&&c<='9')||(c>='a'&&c<='f');}))s.photoIds.push_back(id);
  }
  JsonObject command=j["device_commands"]["waveshare"].as<JsonObject>();
  s.commandId=ascii(command["id"]|"",32);s.commandAction=ascii(command["action"]|"",24);
  if(command["value"].is<const char*>())s.commandText=ascii(command["value"]|"",64);
  s.commandValue=command["value"]|0;s.commandExpires=command["expires"]|int64_t(0);
  return s;
}

}
