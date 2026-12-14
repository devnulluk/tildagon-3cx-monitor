#include "protocol.h"
#include <cassert>
#include <iostream>
using namespace spaceport;
int main(){
 {JsonDocument photos;photos["photo_frame"]["enabled"]=true;photos["photo_frame"]["photos"][0]["id"]=std::string(64,'a');photos["photo_frame"]["photos"][1]["id"]="../invalid";
 assert(parseState(photos,0).photoIds.size()==1);photos["photo_frame"]["enabled"]=false;assert(parseState(photos,0).photoIds.empty());}

 {JsonDocument a;a["own"]["calls"][0]["id"]="example";a["own"]["calls"][0]["announcement_id"]=std::string(64,'a');a["own"]["calls"][0]["announcement_volume"]=100;
 auto t=parseState(a,0);assert(t.calls[0].announcementId==std::string(64,'a')&&t.calls[0].announcementVolume==75);
 a["own"]["calls"][0]["announcement_id"]="../invalid";assert(parseState(a,0).calls[0].announcementId.empty());}
 JsonDocument j;deserializeJson(j,R"({"version":1,"connected":true,"age_seconds":0.2,"own":{"calls":[{"id":"42","state":"ringing","direction":"inbound","peer_number":"07700900123","kind":"ring_group","queue_name":"","ring_group_name":"Operations Office"}]},"team":[{"name":"TB","state":"busy","calls":[{"kind":"internal","peer_first_name":"Example"}]}],"weather":{"available":true,"stale":false,"current":{"temperature_c":14,"condition":"Cloudy"},"rain_next_hour":{"status":"rain_likely"}},"notifications":[{"id":"a","title":"Backup","priority":5,"age_seconds":2,"ttl_seconds":60}]})");
 auto s=parseState(j,100,"+447700900123","Partner","Example");
 assert(s.live&&s.sourceAgeMs==200&&s.calls.size()==1&&s.calls[0].partner);
 assert(s.calls[0].name=="Partner"&&s.calls[0].route=="Example");
 s=parseState(j,100);assert(s.calls[0].route=="Operations Office"&&!s.calls[0].partner);
 assert(s.team[0].peer=="Example"&&s.weather&&s.rain=="Rain in next hour");
 assert(s.notices[0].remainingMs==58000&&s.notices[0].priority==5);
 j["weather"]["rain_next_hour"]["status"]="dry_likely";assert(parseState(j,100).rain=="Dry next hour");
 j["weather"]["stale"]=true;assert(!parseState(j,100).weather);
 j["demo"]=true;assert(!parseState(j,100).live);j["demo"]=false;
 j["age_seconds"]=5;assert(!parseState(j,100).live);j["age_seconds"]=-1;assert(!parseState(j,100).live);
 j["age_seconds"]=0;j["notifications"][0]["age_seconds"]=60;assert(parseState(j,100).notices.empty());
 j["connected"]=false;auto down=parseState(j,100);assert(!down.live&&down.feedLive&&dashboardSnapshot(down).live);
 j["version"]=2;assert(!parseState(j,100).live);
 JsonDocument missing;assert(!parseState(missing,100).live);
 j["version"]=1;j["connected"]=true;j["age_seconds"]=0;
 auto profile=j["partner_profile"].to<JsonObject>();profile["revision"]=2;profile["name"]="Partner";profile["surname"]="Example";
 profile["animation"]="standard";profile["ringtone"]="silent";profile["volume"]=18;j["own"]["calls"][0]["partner"]=true;
 s=parseState(j,100);assert(s.partnerRevision==2&&s.calls[0].partner&&!s.calls[0].partnerDisplay);
 Engine partnerEngine;partnerEngine.accept(s);auto display=partnerEngine.present(200);
 assert(display.view==View::Ringing&&display.cue==Cue::Silent&&!display.partner&&display.volumeOverride==18&&display.title=="Partner Example");
 profile["animation"]="bunny";profile["ringtone"]="priority";
 s=parseState(j,100);partnerEngine.accept(s);display=partnerEngine.present(200);assert(display.partner&&display.cue==Cue::Priority);
 j["own"]["calls"][0]["partner"]=false;s=parseState(j,100,"07700900123");assert(!s.calls[0].partner);
 profile["volume"]=100;j["own"]["calls"][0]["partner"]=true;s=parseState(j,100,"07700900123");assert(s.partnerRevision==-1&&!s.calls[0].partner);
 std::string custom(64,'a');j["own"]["calls"][0]["ringtone_id"]=custom;
 j["ringtone_assets"][0]=custom;j["ringtone_assets"][1]="../bad";
 j["device_commands"]["waveshare"]["action"]="ringtone_test";j["device_commands"]["waveshare"]["value"]=custom;
 s=parseState(j,100);assert(s.calls[0].ringtoneId==custom&&s.ringtoneIds.size()==1&&s.commandText==custom);
 j["own"]["calls"][0]["ringtone_id"]="silent";s=parseState(j,100);partnerEngine.accept(s);assert(partnerEngine.present(200).cue==Cue::Silent);
 std::cout<<"Protocol: routes, partner preferences/revisions, ringtone/volume, weather, expiry and stale/demo checks passed\n";
}
