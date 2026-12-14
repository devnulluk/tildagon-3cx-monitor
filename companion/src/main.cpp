#include <Arduino.h>
#include <Arduino_GFX_Library.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <WebServer.h>
#include <Preferences.h>
#include <Wire.h>
#include <LittleFS.h>
#include <driver/i2s.h>
#include <esp_heap_caps.h>
#include <time.h>
#include "engine.h"
#include "panel_init.h"
#include "ui.h"
#include "festive_audio.h"
#include "festive_pcm.h"
#include "audio_cache.h"
#include "announcement_gate.h"
#include <mbedtls/sha256.h>
#include <mbedtls/platform.h>
#include "protocol.h"
#include "presence.h"
#include "welcome_call.h"
#if __has_include("welcome_audio.private.h")
#include "welcome_audio.private.h"
#define PRIVATE_WELCOME_PCM 1
static constexpr uint32_t WELCOME_DURATION_MS=(WELCOME_SAMPLES*1000u+22049u)/22050u;
#else
static constexpr uint32_t WELCOME_DURATION_MS=1900;
#endif

using namespace spaceport;
static constexpr char VERSION[]="0.15.0";
Preferences prefs;
PhonePresence presence;
volatile bool presenceAudioAllowed=true;
Engine engine,dashboard;
SemaphoreHandle_t stateLock;
Snapshot latest;
std::string reportedCommand,reportedCommandStatus;
uint32_t renderCounter=0;
WebServer web(80);
String ssid,password,origin,token,ca,webKey,partnerNumber,partnerName,partnerSurname;
bool configured=false, demo=false, demoAudio=false, permanentMute=false;
uint32_t demoSince=0,lastRender=0,buttonSince=0,manualPageAt=0;
bool manualPage=false;
int page=0,volume=20,priorityVolume=35,brightness=50;
String serialLine;
String presenceReadKey;
Arduino_ESP32QSPI bus(21,40,46,45,42,41);
class WavesharePanel : public Arduino_ST77916 {
 public: WavesharePanel(Arduino_DataBus* b):Arduino_ST77916(b,GFX_NOT_DEFINED,0,true,360,360){}
 protected: void tftInit() override {_bus->sendCommand(ST77916_SWRESET);delay(120);_bus->batchOperation(panel_init,sizeof(panel_init));_bus->beginWrite();_bus->writeC8D8(ST77916_COLMOD,0x55);_bus->endWrite();invertDisplay(false);}
};
WavesharePanel panel(&bus);
class SpaceportCanvas : public Arduino_Canvas {
 public: SpaceportCanvas():Arduino_Canvas(360,360,&panel){}
 bool begin(int32_t speed=GFX_NOT_DEFINED) override {
   if(!psramFound()){Serial.println("PSRAM_REQUIRED");return false;}
   if(!_framebuffer)_framebuffer=(uint16_t*)heap_caps_aligned_alloc(16,360*360*2,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
   return _framebuffer&&Arduino_Canvas::begin(speed);
 }
};
SpaceportCanvas screen;
volatile Cue audioCue=Cue::Silent;
volatile bool christmasRing=false;
static std::string audioCustomId;
static bool audioIntro=false,audioIntroDone=false;
static uint32_t announcementsPlayed=0;
static std::vector<std::string> cachedRingtones;
static volatile int ringtoneHttp=0,ringtoneStage=0,ringtoneExpected=0,ringtoneErrno=0;
static volatile uint32_t ringtoneBytes=0;
static constexpr size_t FESTIVE_SAMPLES=79380;
volatile bool photoCached=false;
volatile uint32_t photoFrames=0;
static std::string photoShown;
volatile uint32_t audioStarted=0;
volatile bool audioRepeat=false;
volatile int audioVolume=20;
bool audioReady=false,displayReady=false,audioFsReady=false;
DailyWelcomeCall dailyWelcomeCall;
volatile uint32_t pipeUntil=0,pipeStarted=0;
volatile uint32_t toneUntil=0;volatile int toneHz=440,toneChannel=0;
volatile uint32_t audioBytesWritten=0,audioShortWrites=0;
volatile uint32_t audioNonzeroSamples=0;volatile int audioWriteStatus=0;

static void expanderReset() {
  // TCA9554: read-modify-write only P1 (vendor EXIO2), preserve other outputs.
  Wire.begin(11,10,400000);
  auto readReg=[](uint8_t reg)->int {Wire.beginTransmission(0x20);Wire.write(reg);if(Wire.endTransmission(false))return -1; if(Wire.requestFrom(0x20,1)!=1)return -1;return Wire.read();};
  auto writeReg=[](uint8_t reg,uint8_t value){Wire.beginTransmission(0x20);Wire.write(reg);Wire.write(value);return Wire.endTransmission()==0;};
  int dir=readReg(3),out=readReg(1);
  if(dir<0||out<0){Serial.println("DISPLAY_EXPANDER_NOT_FOUND");return;}
  writeReg(3,dir&~2);writeReg(1,out&~2);delay(20);writeReg(1,out|2);delay(120);
}

static volatile int networkStatus=0,networkReportStatus=0;
static volatile uint32_t networkRequestMs=0,networkGoodAt=0,networkSuccesses=0,networkFailures=0;
static bool validOrigin(const String& value) {
  if(!value.startsWith("https://")||value.length()>200)return false;
  String host=value.substring(8);
  if(!host.length()||host.indexOf('/')>=0||host.indexOf('@')>=0||host.indexOf('?')>=0||host.indexOf('#')>=0||host.indexOf('\\')>=0)return false;
  for(char c:host)if(c<=32||c>=127)return false;
  return true;
}
static void provision(const String& line) {
  JsonDocument j;
  if(deserializeJson(j,line)){Serial.println("SETUP_INVALID");return;}
  if(j["command"]=="presence_pair"){presence.pair();Serial.println("PRESENCE_PAIRING");return;}
  if(j["command"]=="presence_enable"){presence.enable(true);Serial.println("PRESENCE_ENABLED");return;}
  if(j["command"]=="status") {
    JsonDocument result;result["version"]=VERSION;result["wifi_connected"]=WiFi.status()==WL_CONNECTED;result["ip"]=WiFi.localIP().toString();result["display_ready"]=displayReady;result["audio_ready"]=audioReady;result["audio_filesystem"]=audioFsReady;result["audio_nonzero_samples"]=audioNonzeroSamples;result["audio_write_status"]=audioWriteStatus;result["audio_bytes_written"]=audioBytesWritten;result["audio_short_writes"]=audioShortWrites;result["test_tone_active"]=toneUntil&&int32_t(toneUntil-millis())>0;result["clock_ready"]=time(nullptr)>1700000000;
    xSemaphoreTake(stateLock,portMAX_DELAY);result["feed_live"]=dashboard.fresh(millis());result["phone_live"]=engine.fresh(millis());result["partner_revision"]=latest.partnerRevision;result["audio_fs_total"]=audioFsReady?LittleFS.totalBytes():0;result["audio_fs_used"]=audioFsReady?LittleFS.usedBytes():0;result["ringtone_expected"]=ringtoneExpected;result["ringtone_http"]=ringtoneHttp;result["ringtone_stage"]=ringtoneStage;result["ringtone_bytes"]=ringtoneBytes;result["announcements_played"]=announcementsPlayed;result["announcement_active"]=audioIntro;result["ringtone_cached"]=cachedRingtones.size();result["photo_cached"]=photoCached;result["photo_frames"]=photoFrames;xSemaphoreGive(stateLock);
    auto ps=presence.status();result["presence_enabled"]=ps.enabled;result["phone_enrolled"]=ps.enrolled;result["phone_nearby"]=ps.nearby(millis());result["pairing"]=presence.pairing();
    Serial.print("SPACEPORT_STATUS ");serializeJson(result,Serial);Serial.println();return;
  }
  if(!j["ssid"].is<const char*>()||!j["password"].is<const char*>()||!j["origin"].is<const char*>()||!j["token"].is<const char*>()||!j["ca"].is<const char*>()||!j["web_key"].is<const char*>()) {Serial.println("SETUP_INVALID");return;}
  String o=j["origin"].as<String>(),cert=j["ca"].as<String>(),k=j["web_key"].as<String>(),t=j["token"].as<String>();
  if(!validOrigin(o)||cert.indexOf("-----BEGIN CERTIFICATE-----")<0||k.length()<16||k.length()>64||t.length()<16||t.length()>512||j["ssid"].as<String>().length()>32||j["password"].as<String>().length()>64){Serial.println("SETUP_INVALID");return;}
  for(char c:t)if(c<=32||c>126){Serial.println("SETUP_INVALID");return;}
  prefs.begin("spaceport",false);
  prefs.putString("ssid",j["ssid"].as<String>());prefs.putString("password",j["password"].as<String>());
  prefs.putString("origin",o);prefs.putString("token",t);prefs.putString("ca",cert);prefs.putString("web_key",k);
  prefs.putString("partner",j["partner_number"]|"");prefs.end();
  prefs.begin("spaceport",false);prefs.putString("partner_name",j["partner_name"]|"Partner");prefs.putString("partner_surname",j["partner_surname"]|"");prefs.end();
  Serial.println("SETUP_SAVED");delay(100);ESP.restart();
}


// HTTPClient decodes chunked responses into this bounded sink.
class BoundedResponse : public Stream {
 public:
  String body;
  size_t write(uint8_t c) override {return write(&c,1);}
  size_t write(const uint8_t* data,size_t size) override {
    if(size>32768-body.length())return 0;
    return body.concat(reinterpret_cast<const char*>(data),size)?size:0;
  }
  int available() override {return 0;}
  int read() override {return -1;}
  int peek() override {return -1;}
  void flush() override {}
};
static uint16_t* callerLogo=nullptr;
static std::string callerLogoId,failedLogoId;
static uint32_t failedLogoAt=0;
class LogoResponse : public Stream {
 public:
  uint8_t* data;size_t used=0;
  explicit LogoResponse(uint8_t* p):data(p){}
  size_t write(uint8_t c) override {return write(&c,1);}
  size_t write(const uint8_t* p,size_t count) override {if(count>259200-used)return 0;memcpy(data+used,p,count);used+=count;return count;}
  int available() override{return 0;}int read() override{return -1;}int peek() override{return -1;}void flush() override{}
};
static bool validLogoId(const std::string& id){if(id.size()!=64)return false;for(char c:id)if(!((c>='0'&&c<='9')||(c>='a'&&c<='f')))return false;return true;}
static void fetchCallerLogo(HTTPClient& http,WiFiClientSecure& tls,const std::string& id){
 if(!validLogoId(id)||id==callerLogoId||(id==failedLogoId&&millis()-failedLogoAt<60000))return;
 auto buffer=(uint16_t*)heap_caps_malloc(259200,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);if(!buffer)return;
 bool ok=false;
 if(http.begin(tls,origin+"/v1/state?logo="+String(id.c_str()))){http.addHeader("Authorization","Bearer "+token);http.addHeader("Accept","application/octet-stream");http.setTimeout(2000);
  int status=http.GET();if(status==200&&http.getSize()==259200){LogoResponse response((uint8_t*)buffer);ok=http.writeToStream(&response)==259200&&response.used==259200;}
  if(!ok)tls.stop();http.end();http.setTimeout(1200);
 }
 if(ok){xSemaphoreTake(stateLock,portMAX_DELAY);auto old=callerLogo;callerLogo=buffer;callerLogoId=id;if(old)heap_caps_free(old);xSemaphoreGive(stateLock);}
 else {heap_caps_free(buffer);failedLogoId=id;failedLogoAt=millis();}
}
static uint16_t* framePhoto=nullptr;
static std::string framePhotoId;
static size_t photoIndex(const Snapshot& s,uint32_t now){
  int pages=dashboardPages(time(nullptr),s.calendarEnabled,true);
  return s.photoIds.empty()?0:(now/(uint32_t(pages)*15000))%s.photoIds.size();
}
class AudioDownload : public Stream {
 File& file;mbedtls_sha256_context hash;size_t capacity;
 public:size_t used=0;
 AudioDownload(File& f,size_t n):file(f),capacity(n){mbedtls_sha256_init(&hash);mbedtls_sha256_starts_ret(&hash,0);}
 ~AudioDownload(){mbedtls_sha256_free(&hash);}
 size_t write(uint8_t b) override{return write(&b,1);}
 size_t write(const uint8_t* data,size_t n) override{
  if(n>capacity-used)return 0;size_t done=file.write(data,n);
  if(done)mbedtls_sha256_update_ret(&hash,data,done);used+=done;ringtoneBytes=used;
  if(done!=n)ringtoneErrno=errno;vTaskDelay(1);return done;
 }
 bool finish(const std::string& id){uint8_t digest[32];char text[65];if(mbedtls_sha256_finish_ret(&hash,digest)!=0)return false;for(int i=0;i<32;i++)sprintf(text+i*2,"%02x",digest[i]);return id==text;}
 int available() override{return 0;}int read() override{return -1;}int peek() override{return -1;}void flush() override{}
};
static String customPath(const std::string& id){return String(audioCachePath(id).c_str());}
static bool audioCached(const std::string& id){return std::find(cachedRingtones.begin(),cachedRingtones.end(),id)!=cachedRingtones.end();}
static void ringtoneTask(void*){
 WiFiClientSecure tls;tls.setCACert(ca.c_str());tls.setHandshakeTimeout(4);HTTPClient http;http.setConnectTimeout(1500);http.setTimeout(4000);http.setReuse(false);
 for(;;){
  if(!audioFsReady||!configured||WiFi.status()!=WL_CONNECTED){vTaskDelay(pdMS_TO_TICKS(2000));continue;}
  std::vector<std::string> wanted;std::string playing;bool busy=false;
  xSemaphoreTake(stateLock,portMAX_DELAY);playing=audioCustomId;
  for(const auto& c:latest.calls)if(active(c)){busy=true;if(validLogoId(c.announcementId))wanted.push_back(c.announcementId);if(validLogoId(c.ringtoneId))wanted.push_back(c.ringtoneId);}
  if(!busy){for(const auto& id:latest.ringtoneIds)if(wanted.size()<2)wanted.push_back(id);for(const auto& id:latest.announcementIds)if(wanted.size()<5)wanted.push_back(id);}
  xSemaphoreGive(stateLock);LittleFS.mkdir("/r");
  for(const auto& id:wanted){
   xSemaphoreTake(stateLock,portMAX_DELAY);bool known=audioCached(id);xSemaphoreGive(stateLock);if(known||!validLogoId(id))continue;
   ringtoneStage=1;String path=customPath(id);LittleFS.mkdir(path.substring(0,path.lastIndexOf('/')));bool ok=LittleFS.exists(path);
   if(!ok&&http.begin(tls,origin+"/v1/state?ringtone="+String(id.c_str()))){
    http.addHeader("Authorization","Bearer "+token);int code=http.GET(),expected=http.getSize();ringtoneHttp=code;ringtoneExpected=expected;ringtoneStage=2;
    if(code==200&&(expected==-1||(expected>=44&&expected<=1800044))){
     size_t limit=expected<0?1800044:size_t(expected);
     if(LittleFS.totalBytes()-LittleFS.usedBytes()<limit+262144){
      File dir=LittleFS.open("/r");File bucket=dir.openNextFile();
      while(bucket){if(bucket.isDirectory()){
       File f=bucket.openNextFile();while(f){String old=f.path();f.close();bool protect=old==customPath(playing);for(const auto& keep:wanted)if(old==customPath(keep))protect=true;
        if(!protect){LittleFS.remove(old);xSemaphoreTake(stateLock,portMAX_DELAY);cachedRingtones.erase(std::remove_if(cachedRingtones.begin(),cachedRingtones.end(),[&](const std::string& v){return old==customPath(v);}),cachedRingtones.end());xSemaphoreGive(stateLock);}f=bucket.openNextFile();}
      }bucket.close();bucket=dir.openNextFile();}
     }
     if(LittleFS.totalBytes()-LittleFS.usedBytes()>=limit+262144){
      String tmp=path+".tmp";File file=LittleFS.open(tmp,"w");
      if(file){ringtoneBytes=0;AudioDownload sink(file,limit);int got=http.writeToStream(&sink);ringtoneStage=3;
       ok=got>=44&&size_t(got)==sink.used&&(expected<0||got==expected)&&sink.finish(id);file.close();
       if(ok){ringtoneStage=4;ok=LittleFS.rename(tmp,path);if(!ok){ringtoneErrno=errno;ringtoneStage=-5;}}
       else{ringtoneErrno=errno;ringtoneStage=-4;}
       if(!ok)LittleFS.remove(tmp);
      }else{ringtoneErrno=errno;ringtoneStage=-3;}
     }else ringtoneStage=-2;
    }
    http.end();tls.stop();
   }
   if(ok){ringtoneStage=5;xSemaphoreTake(stateLock,portMAX_DELAY);if(!audioCached(id))cachedRingtones.push_back(id);xSemaphoreGive(stateLock);}
  }
  vTaskDelay(pdMS_TO_TICKS(3000));
 }
}
static void photoTask(void*){
  WiFiClientSecure tls;tls.setCACert(ca.c_str());tls.setHandshakeTimeout(4);
  HTTPClient http;http.setTimeout(2500);http.setConnectTimeout(1500);http.setReuse(false);
  for(;;){
    std::string wanted;bool busy=false;
    xSemaphoreTake(stateLock,portMAX_DELAY);
    for(const auto& c:latest.calls)if(active(c))busy=true;
    if(!busy&&!latest.photoIds.empty())wanted=latest.photoIds[photoIndex(latest,millis())];
    bool cached=wanted==framePhotoId;
    xSemaphoreGive(stateLock);
    if(configured&&WiFi.status()==WL_CONNECTED&&!busy&&!wanted.empty()&&!cached&&validLogoId(wanted)){
      auto buffer=(uint16_t*)heap_caps_malloc(259200,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
      if(buffer){
        bool ok=false;
        if(http.begin(tls,origin+"/v1/state?photo="+String(wanted.c_str()))){
          http.addHeader("Authorization","Bearer "+token);http.addHeader("Accept","application/octet-stream");
          if(http.GET()==200&&http.getSize()==259200){LogoResponse response((uint8_t*)buffer);ok=http.writeToStream(&response)==259200&&response.used==259200;}
          http.end();tls.stop();
        }
        if(ok){xSemaphoreTake(stateLock,portMAX_DELAY);auto old=framePhoto;framePhoto=buffer;framePhotoId=wanted;photoCached=true;if(old)heap_caps_free(old);xSemaphoreGive(stateLock);}
        else heap_caps_free(buffer);
      }
    }
    vTaskDelay(pdMS_TO_TICKS(3000));
  }
}
static bool drawFramePhoto(const Snapshot& s,uint32_t now){
  if(s.photoIds.empty())return false;
  xSemaphoreTake(stateLock,portMAX_DELAY);
  bool ready=framePhoto&&framePhotoId==s.photoIds[photoIndex(s,now)];
  if(ready){screen.draw16bitRGBBitmap(0,0,framePhoto,360,360);photoFrames++;photoShown=framePhotoId.substr(0,12);}
  xSemaphoreGive(stateLock);return ready;
}
static bool drawCallerLogo(const Presentation& phone,const Snapshot& snapshot){
 const Call* call=nullptr;for(const auto& c:snapshot.calls)if("call:"+c.id==phone.id){call=&c;break;}
 if(!call||!validLogoId(call->logoId))return false;
 xSemaphoreTake(stateLock,portMAX_DELAY);bool ready=callerLogo&&callerLogoId==call->logoId;
 if(ready)screen.draw16bitRGBBitmap(0,0,callerLogo,360,360);xSemaphoreGive(stateLock);
 if(!ready)return false;
 screen.fillRoundRect(72,13,216,27,10,SP_NAVY);label(screen,phone.view==View::Ringing?"INCOMING CALL":phone.body,33,1,SP_CYAN,200);
 screen.fillRoundRect(28,286,304,49,12,SP_NAVY);label(screen,call->name.empty()?call->number:call->name,317,2,SP_WHITE,282);
 return true;
}
static void networkTask(void*) {
  uint32_t lastConnect=0;
  uint32_t lastReport=0,reportSeq=0;String reportBoot=String(esp_random(),HEX)+String(esp_random(),HEX);
  WiFiClientSecure tls;tls.setCACert(ca.c_str());tls.setHandshakeTimeout(4);
  HTTPClient http;http.useHTTP10(false);http.setReuse(true);http.setTimeout(1200);http.setConnectTimeout(1500);http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
  for(;;) {
    bool pollAccepted=false,reportSent=false;
    if(configured&&WiFi.status()!=WL_CONNECTED&&millis()-lastConnect>15000){lastConnect=millis();WiFi.begin(ssid.c_str(),password.c_str());}
    if(configured&&WiFi.status()==WL_CONNECTED&&time(nullptr)>1700000000) {
      if(http.begin(tls,origin+"/v1/state")) {
        http.addHeader("Authorization","Bearer "+token);http.addHeader("Accept","application/json");
        const uint32_t started=millis();
        int code=http.GET();networkStatus=code;
        bool accepted=false;std::string wantedLogo;
        if(code==200&&http.getSize()<=32768) {
          BoundedResponse response;
          if(http.writeToStream(&response)>=0) {
            JsonDocument j;
            if(!deserializeJson(j,response.body)&&j["version"]==1&&j["own"].is<JsonObject>()&&j["team"].is<JsonArray>()) {
              Snapshot s=parseState(j,millis(),partnerNumber.c_str(),partnerName.c_str(),partnerSurname.c_str());xSemaphoreTake(stateLock,portMAX_DELAY);latest=s;engine.accept(s);dashboard.accept(dashboardSnapshot(s));xSemaphoreGive(stateLock);
              accepted=true;pollAccepted=true;networkGoodAt=millis();++networkSuccesses;for(const auto& call:s.calls)if(active(call)&&validLogoId(call.logoId)){wantedLogo=call.logoId;break;}
            } else networkStatus=-1002;
          } else networkStatus=-1001;
        }
        networkRequestMs=millis()-started;
        if(!accepted){++networkFailures;tls.stop();}
        http.end();
        if(accepted&&!wantedLogo.empty()&&wantedLogo!=callerLogoId){fetchCallerLogo(http,tls,wantedLogo);reportSent=true;}
        if(accepted&&millis()-lastReport>=10000){
          reportSent=true;
          lastReport=millis();JsonDocument report;report["device"]="waveshare";report["boot"]=reportBoot;report["seq"]=++reportSeq;report["version"]=VERSION;
          xSemaphoreTake(stateLock,portMAX_DELAY);
          auto settings=report["settings"].to<JsonObject>();settings["volume"]=volume;settings["priority_volume"]=priorityVolume;settings["brightness"]=brightness;settings["muted"]=permanentMute;settings["demo"]=demo;settings["page"]=page;settings["frame_counter"]=renderCounter;settings["presence_enabled"]=presence.status().enabled;settings["phone_nearby"]=presence.allows();
          settings["announcement_preview"]=audioCached(latest.announcementPreview)?latest.announcementPreview:"";settings["announcement_cached"]=0;for(const auto& id:latest.announcementIds)if(audioCached(id))settings["announcement_cached"]=settings["announcement_cached"].as<int>()+1;settings["announcements_played"]=announcementsPlayed;settings["ringtone_cached"]=cachedRingtones.size();settings["partner_revision"]=latest.partnerRevision;settings["photo_cached"]=photoCached;settings["photo_frames"]=photoFrames;settings["photo_shown"]=photoShown;
          if(!reportedCommand.empty()){report["ack"]["id"]=reportedCommand;report["ack"]["status"]=reportedCommandStatus;}
          xSemaphoreGive(stateLock);String json;serializeJson(report,json);
          if(http.begin(tls,origin+"/v1/state")){http.addHeader("Authorization","Bearer "+token);http.addHeader("Content-Type","application/json");networkReportStatus=http.POST(json);BoundedResponse reply;http.writeToStream(&reply);http.end();}
        }
      }
    }
    vTaskDelay(pdMS_TO_TICKS(pollAccepted&&!reportSent?750:50));
  }
}

static void audioTask(void*) {
  i2s_config_t conf={};conf.mode=i2s_mode_t(I2S_MODE_MASTER|I2S_MODE_TX);conf.sample_rate=44100;
  // Match the vendor audio library legacy-I2S transfer configuration.
  conf.bits_per_sample=I2S_BITS_PER_SAMPLE_16BIT;conf.channel_format=I2S_CHANNEL_FMT_RIGHT_LEFT;
  conf.communication_format=I2S_COMM_FORMAT_STAND_I2S;conf.intr_alloc_flags=ESP_INTR_FLAG_LEVEL1;
  conf.dma_buf_count=16;conf.dma_buf_len=512;conf.fixed_mclk=1;conf.mclk_multiple=I2S_MCLK_MULTIPLE_128;conf.use_apll=false;conf.tx_desc_auto_clear=true;
  i2s_pin_config_t pins={};pins.mck_io_num=I2S_PIN_NO_CHANGE;pins.bck_io_num=48;pins.ws_io_num=38;pins.data_out_num=47;pins.data_in_num=I2S_PIN_NO_CHANGE;
  audioReady=i2s_driver_install(I2S_NUM_0,&conf,0,nullptr)==ESP_OK&&i2s_set_pin(I2S_NUM_0,&pins)==ESP_OK;
  if(audioReady){i2s_zero_dma_buffer(I2S_NUM_0);audioReady=i2s_set_sample_rates(I2S_NUM_0,44100)==ESP_OK;i2s_start(I2S_NUM_0);}
  bool fsReady=LittleFS.begin(false,"/littlefs",10,"littlefs"); // Never format an existing filesystem on failure.
  audioFsReady=fsReady;
  File wav;bool wavReady=false;uint32_t wavRate=22050;
  static int16_t samples[1024];uint8_t pcm[1024];uint32_t position=0,previousStart=0,lastPipeStart=0,pipePosition=0;std::string previousCustom;
  for(;;) {
    if(toneUntil&&int32_t(toneUntil-millis())<=0)toneUntil=0;
    if(pipeUntil&&int32_t(pipeUntil-millis())<=0)pipeUntil=0;
    Cue cue=audioCue;bool festive=christmasRing;uint32_t start=audioStarted;std::string custom;
    xSemaphoreTake(stateLock,portMAX_DELAY);custom=audioCustomId;xSemaphoreGive(stateLock);
    if(start!=previousStart||custom!=previousCustom){position=0;previousStart=start;previousCustom=custom;wav.close();wavReady=false;
      static const char* names[]={"","direct","internal","queue","group","priority","partner","info","urgent"};
      if(fsReady&&cue!=Cue::Silent&&(!festive||!custom.empty())){
        wav=LittleFS.open(custom.empty()?String("/sounds/")+names[int(cue)]+".wav":customPath(custom),"r");
        uint8_t h[44];if(wav&&wav.read(h,44)==44&&memcmp(h,"RIFF",4)==0&&memcmp(h+8,"WAVEfmt ",8)==0&&h[16]==16&&h[20]==1&&h[22]==1&&h[34]==16&&memcmp(h+36,"data",4)==0){
          wavRate=uint32_t(h[24])|(uint32_t(h[25])<<8)|(uint32_t(h[26])<<16)|(uint32_t(h[27])<<24);wavReady=wavRate==22050||wavRate==44100;
        }
      }
    }
    size_t pcmBytes=0,needed=wavRate==44100?1024:512;
    if(cue!=Cue::Silent&&wavReady)while(pcmBytes<needed){
      size_t got=wav.read(pcm+pcmBytes,needed-pcmBytes);pcmBytes+=got;
      if(pcmBytes==needed||!audioRepeat)break;
      if(!got&&wav.size()<=44)break;if(!wav.seek(44))break;
    }
    if(cue!=Cue::Silent&&wavReady&&!pcmBytes){
      xSemaphoreTake(stateLock,portMAX_DELAY);
      if(audioIntro&&!audioIntroDone&&audioStarted==start&&audioCustomId==custom){audioIntroDone=true;announcementsPlayed++;}
      xSemaphoreGive(stateLock);
    }
    uint32_t nonzero=0,blockNow=millis();bool pipeActive=pipeUntil&&int32_t(pipeUntil-blockNow)>0&&cue==Cue::Silent&&!permanentMute&&presenceAudioAllowed;
    if(pipeStarted!=lastPipeStart){lastPipeStart=pipeStarted;pipePosition=0;}
    for(int i=0;i<512;i++,position++) {
      float value=0,t=position/44100.f;
      if(toneUntil&&int32_t(toneUntil-millis())>0&&!permanentMute)value=sinf(t*6.2831853f*toneHz)*.6f;
      else if(pipeActive){
#ifdef PRIVATE_WELCOME_PCM
        uint32_t at=((pipePosition+i)/2)*2;
        if(at+1<sizeof(WELCOME_PCM))value=int16_t(uint16_t(WELCOME_PCM[at])|(uint16_t(WELCOME_PCM[at+1])<<8))/32768.f;
#else
        value=welcomePipe((pipePosition+i)/44100.f);
#endif
      }
      else if(cue!=Cue::Silent&&wavReady){
        size_t at=size_t(wavRate==44100?i:i/2)*2;
        if(at+1<pcmBytes){float first=int16_t(uint16_t(pcm[at])|(uint16_t(pcm[at+1])<<8));
          if(wavRate==22050&&(i&1)&&at+3<pcmBytes)first=(first+int16_t(uint16_t(pcm[at+2])|(uint16_t(pcm[at+3])<<8)))*.5f;
          value=first/32768.f;
        }
      }
      else if(cue!=Cue::Silent&&festive&&(audioRepeat||t<.9f)){
        size_t at=(position/2)%FESTIVE_SAMPLES;float v=cachedBell(int(cue),at);
        if(position&1)v=(v+cachedBell(int(cue),(at+1)%FESTIVE_SAMPLES))*.5f;
        value=v/32768.f;
      }
      else if(cue!=Cue::Silent&&(audioRepeat||t<.9f)){
        static const float tunes[9][4]={{0,0,0,0},{523,659,784,659},{440,660,440,660},{587,740,880,740},{440,554,659,554},{880,1109,1320,1109},{659,784,988,1175},{784,1047,0,0},{440,554,440,554}};
        float within=fmodf(t,.18f),f=tunes[int(cue)][int(t/.18f)%4];
        if(f>0&&within<.15f&&(fmodf(t,2.8f)<1.3f||!audioRepeat))value=sinf(within*6.2831853f*f)*fminf(1.f,within/.012f)*fminf(1.f,(.15f-within)/.04f)*.6f;
      }
      if(!presenceAudioAllowed||permanentMute)value=0;
      int16_t v=int16_t(std::max(-30000.f,std::min(30000.f,value*24000.f*audioVolume/100.f)));if(v)nonzero++;
      int16_t left=v,right=v;if(toneUntil){if(toneChannel==1)right=0;else if(toneChannel==2)left=0;else if(toneChannel==3)right=-right;}
      samples[i*2]=left;samples[i*2+1]=right;
    }
    if(pipeActive)pipePosition+=512;audioNonzeroSamples+=nonzero;
    size_t offset=0;if(audioReady)while(offset<sizeof(samples)){
      size_t written=0;audioWriteStatus=i2s_write(I2S_NUM_0,(uint8_t*)samples+offset,sizeof(samples)-offset,&written,pdMS_TO_TICKS(50));audioBytesWritten+=written;
      if(written<sizeof(samples)-offset)audioShortWrites++;offset+=written;
      if(audioWriteStatus!=ESP_OK||!written)break;
    }else vTaskDelay(pdMS_TO_TICKS(12));
  }
}

static void setSound(const Presentation& p) {
  if(p.view==View::Ringing)toneUntil=0;
  if(p.view==View::Ringing||p.view==View::Call||p.view==View::Notice)pipeUntil=0;
  static AnnouncementGate gate;static std::string introCall;static bool lastIntro=false;
  static std::string lastId;static Cue last=Cue::Silent;static bool lastFestive=false;static std::string lastCustom;
  std::string custom;
  xSemaphoreTake(stateLock,portMAX_DELAY);if(p.cue!=Cue::Silent&&validLogoId(p.ringtoneId)&&audioCached(p.ringtoneId))custom=p.ringtoneId;xSemaphoreGive(stateLock);
  xSemaphoreTake(stateLock,portMAX_DELAY);
  if(audioIntroDone){gate.finish(introCall);audioIntroDone=false;}
  const bool intro=gate.choose(p,presence.allows()&&!permanentMute&&(!demo||demoAudio||p.priority),validLogoId(p.announcementId)&&audioCached(p.announcementId));
  xSemaphoreGive(stateLock);
  if(intro)custom=p.announcementId;
  bool wantFestive=custom.empty()&&christmas(time(nullptr))&&p.view==View::Ringing&&p.cue!=Cue::Silent;
  if(!presence.allows()||permanentMute||(demo&&!demoAudio&&!p.priority)) {pipeUntil=0;audioCue=Cue::Silent;christmasRing=false;lastFestive=false;last=Cue::Silent;lastId=p.id;return;}
  if(p.view==View::Notice&&p.id==lastId&&p.cue==Cue::Silent) {
    if(millis()-audioStarted>900)audioCue=Cue::Silent;
    return;
  }
  const int desiredVolume=intro?p.announcementVolume:p.volumeOverride>=0?std::max(0,std::min(75,p.volumeOverride)):p.priority?priorityVolume:volume;
  if(p.cue!=last||p.id!=lastId||audioVolume!=desiredVolume||wantFestive!=lastFestive||custom!=lastCustom||intro!=lastIntro) {xSemaphoreTake(stateLock,portMAX_DELAY);audioCustomId=custom;audioIntro=intro;audioIntroDone=false;xSemaphoreGive(stateLock);if(intro)introCall=p.id;lastIntro=intro;lastCustom=custom;christmasRing=wantFestive;lastFestive=wantFestive;audioCue=Cue::Silent;audioStarted=millis();audioRepeat=p.view==View::Ringing&&!intro;
    audioVolume=desiredVolume;audioCue=p.cue;last=p.cue;lastId=p.id;}
}

static bool authenticate() {
  if(!configured||webKey.length()<16||!web.authenticate("spaceport",webKey.c_str())) {web.requestAuthentication();return false;}return true;
}
static const char WEB_PAGE[] PROGMEM=R"HTML(<!doctype html><meta name="viewport" content="width=device-width"><title>Spaceport</title><style>body{background:#060b18;color:#c8ecff;font:18px system-ui;max-width:650px;margin:35px auto;padding:20px}button,input{font:inherit;padding:12px;margin:5px;background:#142840;color:#d4faff;border:1px solid #367b99;border-radius:12px}h1{color:#49e5f5}small{color:#8fa8b4}</style><h1>SPACEPORT</h1><p>Audio and display companion to Spaceagon</p><p id="state">Connecting...</p><button onclick="act('mute')">Mute</button><button onclick="act('unmute')">Unmute</button><button onclick="act('silence')">Silence this alert</button><button onclick="act('dismiss')">Clear local notice</button><button onclick="act('page')">Next idle screen</button><h2>iPhone presence</h2><p id="presence"></p><button onclick="act('presence_on')">Only ring nearby</button><button onclick="act('presence_off')">Disable presence gate</button><button onclick="act('presence_pair')">Pair iPhone (2 minutes)</button><button onclick="if(confirm('Forget paired phone?'))act('presence_forget')">Forget phone</button><p>Nearby threshold (dBm)<input type="number" min="-95" max="-35" value="-72" onchange="act('presence_threshold',this.value)"></p><p>Away timeout (seconds)<input type="number" min="15" max="300" value="60" onchange="act('presence_timeout',this.value)"></p><p>Ring volume <input id="vol" type="range" min="0" max="75" value="20" onchange="act('volume',this.value)"></p><p>Priority volume <input type="range" min="0" max="75" value="35" onchange="act('priority_volume',this.value)"></p><p>Display brightness <input type="range" min="5" max="100" value="50" onchange="act('brightness',this.value)"></p><button onclick="act('test')">Test sound</button><button onclick="act('welcome_sound_test')">Test boatswain call</button><button onclick="act('test_tone',440)">Steady tone (60s)</button><button onclick="act('stop_tone')">Stop tone</button><button onclick="act('demo')">Visual demo</button><button onclick="act('live')">Return to live</button><p><small>Local acknowledgement affects Spaceport only. Calls and DND remain on Spaceagon. Demo sound is off; Test sound plays one short chime.</small></p><script>async function act(action,value){await fetch('/action',{method:'POST',headers:{'Content-Type':'application/json','X-Spaceport':'1'},body:JSON.stringify({action,value:Number(value)})});poll()}async function poll(){let s=await(await fetch('/status')).json();document.querySelector('#state').textContent=`${s.live?'LIVE':'OFFLINE'} / ${s.muted?'MUTED':'SOUND ON'} / ${s.demo?'DEMO':'LIVE DATA'} / v${s.version}`;document.querySelector('#vol').value=s.volume;document.querySelector('#presence').textContent=`${s.presence_enabled?'ENABLED':'DISABLED'} / ${s.pairing?'PAIR NOW':!s.phone_enrolled?'NOT PAIRED':s.phone_nearby?'PHONE NEARBY':'QUIET - PHONE AWAY'} / RSSI ${s.presence_rssi} dBm`}setInterval(poll,3000);poll()</script>)HTML";
static void webSetup() {
  const char* headers[]={"X-Spaceport","Authorization"};web.collectHeaders(headers,2);
  web.on("/presence-link",HTTP_GET,[]{if(!authenticate())return;JsonDocument j;j["url"]="http://"+WiFi.localIP().toString()+"/v1/presence";j["token"]=presenceReadKey;String out;serializeJson(j,out);web.sendHeader("Cache-Control","no-store");web.send(200,"application/json",out);});
  web.on("/v1/presence",HTTP_GET,[]{
    String expected="Bearer "+presenceReadKey,actual=web.header("Authorization");unsigned difference=actual.length()^expected.length();
    for(size_t i=0;i<expected.length();i++)difference|=uint8_t(expected[i])^uint8_t(i<actual.length()?actual[i]:0);
    if(difference){web.send(401,"application/json","{}");return;}
    auto ps=presence.status();JsonDocument j;j["version"]=1;j["enabled"]=ps.enabled;j["enrolled"]=ps.enrolled;j["nearby"]=ps.nearby(millis());j["timeout_seconds"]=ps.grace/1000;j["rssi"]=ps.rssi;
    String out;serializeJson(j,out);web.sendHeader("Cache-Control","no-store");web.send(200,"application/json",out);
  });
  web.on("/",HTTP_GET,[]{if(authenticate())web.send(200,"text/html",FPSTR(WEB_PAGE));});
  web.on("/status",HTTP_GET,[]{if(!authenticate())return;JsonDocument j;xSemaphoreTake(stateLock,portMAX_DELAY);j["live"]=dashboard.fresh(millis());j["phone_live"]=engine.fresh(millis());xSemaphoreGive(stateLock);j["network_status"]=networkStatus;j["report_status"]=networkReportStatus;j["request_ms"]=networkRequestMs;j["feed_age_ms"]=networkGoodAt?millis()-networkGoodAt:0xffffffff;j["network_successes"]=networkSuccesses;j["network_failures"]=networkFailures;j["wifi_rssi"]=WiFi.RSSI();j["uptime_ms"]=millis();j["version"]=VERSION;j["muted"]=permanentMute;j["demo"]=demo;j["volume"]=volume;j["brightness"]=brightness;j["ringtone_errno"]=ringtoneErrno;j["announcements_played"]=announcementsPlayed;j["announcement_active"]=audioIntro;j["ringtone_cached"]=cachedRingtones.size();j["ringtone_stage"]=ringtoneStage;j["ringtone_expected"]=ringtoneExpected;j["ringtone_bytes"]=ringtoneBytes;j["ringtone_http"]=ringtoneHttp;j["audio_fs_total"]=audioFsReady?LittleFS.totalBytes():0;j["audio_fs_used"]=audioFsReady?LittleFS.usedBytes():0;j["audio_ready"]=audioReady;j["welcome_call_day"]=dailyWelcomeCall.lastDay;j["welcome_call_active"]=pipeUntil&&int32_t(pipeUntil-millis())>0;j["audio_nonzero_samples"]=audioNonzeroSamples;j["free_heap"]=ESP.getFreeHeap();j["minimum_heap"]=ESP.getMinFreeHeap();auto ps=presence.status();j["presence_enabled"]=ps.enabled;j["phone_enrolled"]=ps.enrolled;j["phone_nearby"]=ps.nearby(millis());j["presence_rssi"]=ps.rssi;j["presence_threshold"]=ps.threshold;j["presence_timeout"]=ps.grace/1000;j["pairing"]=presence.pairing();String out;serializeJson(j,out);web.sendHeader("Cache-Control","no-store");web.send(200,"application/json",out);});
  web.on("/action",HTTP_POST,[]{
    if(!authenticate())return;
    if(web.header("X-Spaceport")!="1"||web.arg("plain").length()>256){web.send(400);return;}
    JsonDocument j;if(deserializeJson(j,web.arg("plain"))){web.send(400);return;}
    String a=j["action"]|"";
    xSemaphoreTake(stateLock,portMAX_DELAY);Presentation phone=engine.present(millis());Presentation shown=dashboard.present(millis());Presentation p=phone.view==View::Ringing?phone:shown;
    if(a=="welcome_sound_test"){
      if(!presence.allows()||permanentMute||phone.view==View::Ringing||phone.view==View::Call||shown.view==View::Notice){xSemaphoreGive(stateLock);web.send(409,"application/json","{\"ok\":false}");return;}
      toneUntil=0;audioCue=Cue::Silent;audioVolume=volume;pipeStarted=millis();pipeUntil=pipeStarted+WELCOME_DURATION_MS;
    }
    else if(a=="presence_on")presence.enable(true);
    else if(a=="presence_off")presence.enable(false);
    else if(a=="presence_pair")presence.pair();
    else if(a=="presence_forget")presence.forget();
    else if(a=="presence_threshold")presence.threshold(j["value"]|-72);
    else if(a=="presence_timeout")presence.timeout(j["value"]|60);
    else if(a=="mute"){toneUntil=0;pipeUntil=0;permanentMute=true;engine.muted=true;dashboard.muted=true;audioCue=Cue::Silent;}
    else if(a=="unmute"){permanentMute=false;engine.muted=false;dashboard.muted=false;}
    else if(a=="silence"){toneUntil=0;pipeUntil=0;engine.silence(p);dashboard.silence(p);audioCue=Cue::Silent;}
    else if(a=="dismiss"){dashboard.acknowledge(shown);audioCue=Cue::Silent;}
    else if(a=="page"){page=(page+1)%dashboardPages(time(nullptr),latest.calendarEnabled,!latest.photoIds.empty());manualPage=true;manualPageAt=millis();}
    else if(a=="volume")volume=constrain(j["value"]|20,0,75);
    else if(a=="priority_volume")priorityVolume=constrain(j["value"]|35,0,75);
    else if(a=="brightness"){brightness=constrain(j["value"]|50,5,100);ledcWrite(0,brightness*255/100);}
    else if(a=="demo"){demo=true;demoAudio=false;demoSince=millis();audioCue=Cue::Silent;}
    else if(a=="live"){demo=false;audioCue=Cue::Silent;}
    else if(a=="test_tone"){pipeUntil=0;audioCue=Cue::Silent;audioStarted=millis();audioVolume=35;toneHz=constrain(j["value"]|440,100,2000);toneChannel=constrain(j["channel"]|0,0,3);toneUntil=millis()+60000;}
    else if(a=="stop_tone"){toneUntil=0;pipeUntil=0;audioCue=Cue::Silent;}
    else if(a=="test"){toneUntil=0;pipeUntil=0;audioStarted=millis();audioRepeat=false;audioVolume=volume;christmasRing=christmas(time(nullptr));audioCustomId.clear();audioCue=Cue::Info;}
    else {xSemaphoreGive(stateLock);web.send(400);return;}
    xSemaphoreGive(stateLock);
    prefs.begin("spaceport",false);prefs.putInt("brightness",brightness);prefs.putInt("volume",volume);prefs.putInt("priority",priorityVolume);prefs.putBool("muted",permanentMute);prefs.end();web.send(200,"application/json","{\"ok\":true}");
  });web.begin();
}

static Presentation demoPresentation(uint32_t now) {
  Presentation p;int step=((now-demoSince)/6000)%(2+dashboardPages(time(nullptr),latest.calendarEnabled,!latest.photoIds.empty()));
  if(step<2){p.view=View::Notice;p.priority=step==1;p.id="demo";p.title=step==1?"Storage needs attention":"Backup complete";p.body=step==1?"An example urgent alert. Hold BOOT to clear.":"All files copied successfully.";p.kind=step==1?"failure":"success";p.progress=step==0?73:-1;}
  else p.view=View::Idle;
  return p;
}

static void* tlsCalloc(size_t count,size_t size){return heap_caps_calloc(count,size,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);}
void setup() {
  // TLS record buffers and large JSON allocations belong in PSRAM.
  // DMA and FreeRTOS allocations still explicitly require internal memory.
  if(psramFound()){heap_caps_malloc_extmem_enable(4096);mbedtls_platform_set_calloc_free(tlsCalloc,heap_caps_free);}
  Serial.setRxBufferSize(8192);Serial.begin(115200);pinMode(0,INPUT_PULLUP);pinMode(5,OUTPUT);digitalWrite(5,LOW);
  prefs.begin("spaceport",true);ssid=prefs.getString("ssid");password=prefs.getString("password");origin=prefs.getString("origin");token=prefs.getString("token");ca=prefs.getString("ca");webKey=prefs.getString("web_key");partnerNumber=prefs.getString("partner");partnerName=prefs.getString("partner_name","Partner");partnerSurname=prefs.getString("partner_surname");brightness=constrain(prefs.getInt("brightness",50),5,100);volume=prefs.getInt("volume",20);priorityVolume=prefs.getInt("priority",35);permanentMute=prefs.getBool("muted",false);dailyWelcomeCall.lastDay=prefs.getUInt("whistle_day",0);prefs.end();
  configured=validOrigin(origin)&&token.length()>=16&&webKey.length()>=16;engine.muted=permanentMute;dashboard.muted=permanentMute;
  stateLock=xSemaphoreCreateMutex();
  xTaskCreatePinnedToCore(audioTask,"audio",8192,nullptr,2,nullptr,0);
  uint32_t audioWait=millis();while(!audioReady&&millis()-audioWait<3000)delay(1);
  expanderReset();displayReady=screen.begin(40000000);ledcSetup(0,5000,8);ledcAttachPin(5,0);ledcWrite(0,brightness*255/100);
  if(!displayReady)Serial.println("DISPLAY_INIT_FAILED");
  WiFi.mode(WIFI_STA);WiFi.setHostname("spaceport");if(configured)WiFi.begin(ssid.c_str(),password.c_str());
  configTzTime("GMT0BST,M3.5.0/1,M10.5.0","pool.ntp.org","time.cloudflare.com");
  xTaskCreatePinnedToCore(networkTask,"network",16384,nullptr,1,nullptr,0);
  xTaskCreatePinnedToCore(ringtoneTask,"ringtones",12288,nullptr,1,nullptr,1);
  xTaskCreatePinnedToCore(photoTask,"photos",12288,nullptr,1,nullptr,0);
  presence.begin();
  prefs.begin("presence",false);presenceReadKey=prefs.getString("read_key");
  if(presenceReadKey.length()!=64){char key[65];for(int i=0;i<8;i++)snprintf(key+i*8,9,"%08lx",(unsigned long)esp_random());presenceReadKey=key;prefs.putString("read_key",presenceReadKey);}prefs.end();
  webSetup();Serial.println("SPACEPORT_READY 0.7.0");
}
void loop() {
  presence.tick();presenceAudioAllowed=presence.allows();web.handleClient();
  static std::string lastRemoteCommand;
  xSemaphoreTake(stateLock,portMAX_DELAY);
  if(latest.commandExpires>time(nullptr)&&!latest.commandId.empty()&&latest.commandId!=lastRemoteCommand){
    bool commandAccepted=true;
    lastRemoteCommand=latest.commandId;const auto& a=latest.commandAction;int value=latest.commandValue;
    auto p=dashboard.present(millis());
    if(a=="volume")volume=constrain(value,0,75);
    else if(a=="priority_volume")priorityVolume=constrain(value,0,75);
    else if(a=="brightness")brightness=constrain(value,5,100);
    else if(a=="mute"){permanentMute=true;engine.muted=true;dashboard.muted=true;toneUntil=0;pipeUntil=0;audioCue=Cue::Silent;}
    else if(a=="unmute"){permanentMute=false;engine.muted=false;dashboard.muted=false;}
    else if(a=="silence"){engine.silence(engine.present(millis()));dashboard.silence(p);toneUntil=0;pipeUntil=0;audioCue=Cue::Silent;}
    else if(a=="dismiss")dashboard.acknowledge(p);
    else if(a=="page"){page=(page+1)%dashboardPages(time(nullptr),latest.calendarEnabled,!latest.photoIds.empty());manualPage=true;manualPageAt=millis();}
    else if(a=="demo"){demo=true;demoAudio=false;demoSince=millis();}
    else if(a=="live")demo=false;
    else if(a=="ringtone_test"){
      bool onCall=false;for(const auto& call:latest.calls)if(active(call))onCall=true;
      if(!onCall&&validLogoId(latest.commandText)&&audioCached(latest.commandText)){
        audioIntro=false;audioIntroDone=false;toneUntil=pipeUntil=0;audioStarted=millis();audioRepeat=false;audioVolume=volume;christmasRing=false;audioCustomId=latest.commandText;audioCue=Cue::Info;
      }else commandAccepted=false;
    }
    else if(a=="test"){toneUntil=0;pipeUntil=0;audioStarted=millis();audioRepeat=false;audioVolume=volume;christmasRing=christmas(time(nullptr));audioCustomId.clear();audioCue=Cue::Info;}
    prefs.begin("spaceport",false);prefs.putInt("brightness",brightness);prefs.putInt("volume",volume);prefs.putInt("priority",priorityVolume);prefs.putBool("muted",permanentMute);prefs.end();
    reportedCommand=lastRemoteCommand;reportedCommandStatus=commandAccepted?"applied":"rejected";
  }
  xSemaphoreGive(stateLock);
  while(Serial.available()) {char c=Serial.read();if(c=='\n'){provision(serialLine);serialLine="";}else if(c!='\r'){if(serialLine.length()<8192)serialLine+=c;else serialLine="";}}
  uint32_t now=millis();bool down=digitalRead(0)==LOW;
  if(down&&!buttonSince)buttonSince=now;
  if(!down&&buttonSince) {
    uint32_t held=now-buttonSince;buttonSince=0;
    if(held>=40){xSemaphoreTake(stateLock,portMAX_DELAY);auto phone=engine.present(now);auto shown=dashboard.present(now);auto p=phone.view==View::Ringing?phone:shown;
      if(held>1500&&shown.view==View::Notice)dashboard.acknowledge(shown);
      else if(p.view==View::Ringing||p.view==View::Notice){engine.silence(p);dashboard.silence(p);}
      else if(held>1500){demo=!demo;demoAudio=false;demoSince=now;}
      else {page=(page+1)%dashboardPages(time(nullptr),latest.calendarEnabled,!latest.photoIds.empty());manualPage=true;manualPageAt=now;}
      toneUntil=0;pipeUntil=0;audioCue=Cue::Silent;xSemaphoreGive(stateLock);}
  }
  if(demo&&now-demoSince>120000)demo=false;
  if(now-lastRender>=100) {
    lastRender=now;xSemaphoreTake(stateLock,portMAX_DELAY);Presentation phone=engine.present(now);Presentation p=dashboard.present(now);Snapshot s=latest;xSemaphoreGive(stateLock);
    renderCounter++;
    // Urgent notifications interrupt the visual tour; phone priority controls audio only.
    if(demo&&!p.priority)p=demoPresentation(now);
    if(phone.view==View::Call||phone.view==View::Ringing)pipeUntil=0;
    setSound(audioPresentation(phone,p));
    int idlePage=manualPage&&uint32_t(now-manualPageAt)<20000u?page:dashboardPageAt(time(nullptr),now,s.calendarEnabled,!s.photoIds.empty());
    if(demo&&p.view==View::Idle)idlePage=std::max(0,int(((now-demoSince)/6000)%(2+dashboardPages(time(nullptr),latest.calendarEnabled,!latest.photoIds.empty())))-2);
    bool away=presence.status().enabled&&!presence.allows();
    static uint32_t awaySince=0,welcomeUntil=0;bool welcomeStarted=false;
    if(away&&!awaySince)awaySince=now;
    if(!away&&awaySince){if(now-awaySince>5000){welcomeUntil=now+2300;welcomeStarted=true;}awaySince=0;}
    if(phone.view==View::Ringing||phone.view==View::Call||p.view!=View::Idle||(welcomeUntil&&int32_t(now-welcomeUntil)>=0))welcomeUntil=0;
    if(welcomeStarted&&welcomeUntil&&!demo&&time(nullptr)>1700000000){
      time_t epoch=time(nullptr);tm local={};localtime_r(&epoch,&local);
      uint32_t day=(local.tm_year+1900)*10000+(local.tm_mon+1)*100+local.tm_mday;
      if(dailyWelcomeCall.claim(day)){
        prefs.begin("spaceport",false);prefs.putUInt("whistle_day",day);prefs.end();
        if(!permanentMute&&volume>0&&presence.allows()){toneUntil=0;audioCue=Cue::Silent;audioVolume=volume;pipeStarted=now;pipeUntil=now+WELCOME_DURATION_MS;}
      }
    }
    ledcWrite(0,(away?std::min(brightness,15):brightness)*255/100);
    if(displayReady&&away){screen.fillScreen(0);screen.drawRoundRect(157,130,46,37,7,SP_CYAN);screen.drawCircle(180,127,15,SP_CYAN);screen.fillRect(154,131,52,12,0);screen.drawRoundRect(157,137,46,37,7,SP_CYAN);label(screen,"AWAY",213,3,SP_WHITE);label(screen,"PHONE NOT NEARBY",250,1,SP_CYAN);screen.flush();}
    else if(displayReady&&welcomeUntil&&int32_t(welcomeUntil-now)>0){renderWelcome(screen,now);screen.flush();}
    else if(displayReady&&(phone.view==View::Ringing||phone.view==View::Call)&&(!p.priority||phone.priority)&&drawCallerLogo(phone,s)){screen.flush();}
    else if(displayReady&&p.view==View::Idle&&!s.photoIds.empty()&&idlePage==dashboardPages(time(nullptr),s.calendarEnabled)&&drawFramePhoto(s,now)){screen.flush();}
    else if(displayReady){render(screen,p,s,now,idlePage,configured,(presence.status().enabled?String(""):WiFi.localIP().toString()).c_str(),permanentMute,demo);screen.flush();}
  }
  delay(2);
}

