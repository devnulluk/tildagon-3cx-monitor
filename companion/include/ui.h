#pragma once
#include <Arduino_GFX_Library.h>
#include <Fonts/FreeSansBold24pt7b.h>
#include <Fonts/FreeSansBold12pt7b.h>
#include <Fonts/FreeSans9pt7b.h>
#include <time.h>
#include "engine.h"
#include "arecibo.h"
#include "christmas_pixels.h"
#include "christmas_days.h"
#include "christmas_sprites.h"
#include "christmas_bauble.h"

namespace spaceport {
constexpr uint16_t SP_NAVY=0x0043, SP_CYAN=0x37df, SP_PINK=0xfb76, SP_GOLD=0xfe4a, SP_WHITE=0xefbf, SP_DIM=0x7452;
inline void label(Arduino_GFX& g,const std::string& text,int y,int size=1,uint16_t colour=SP_WHITE,int width=280) {
  const GFXfont* f=size==3?&FreeSansBold24pt7b:size==2?&FreeSansBold12pt7b:&FreeSans9pt7b;
  std::string value=ascii(text,100);int16_t x1,y1;uint16_t w,h;
  g.setFont(f);g.setTextSize(1);g.getTextBounds(value.c_str(),0,y,&x1,&y1,&w,&h);
  if(w>width&&size>1){label(g,value,y,size-1,colour,width);return;}
  bool cut=false;
  while(w>width&&value.size()>3){value.pop_back();cut=true;g.getTextBounds((value+"...").c_str(),0,y,&x1,&y1,&w,&h);}
  if(cut)value+="...";
  g.getTextBounds(value.c_str(),0,y,&x1,&y1,&w,&h);
  g.setTextColor(colour);g.setCursor(180-int(w)/2-x1,y);g.print(value.c_str());
}
inline void arc(Arduino_GFX& g,int radius,float start,float end,uint16_t c,int thick=2) {
  for(float a=start;a<end;a+=.018f) {
    int x=180+cosf(a)*radius,y=180+sinf(a)*radius;g.fillCircle(x,y,thick,c);
  }
}
inline void backdrop(Arduino_GFX& g,uint32_t now,uint16_t accent) {
  g.fillScreen(SP_NAVY);
  for(int i=0;i<58;i++) {
    int x=(i*83+31)%360,y=(i*137+17)%360;
    if((x-180)*(x-180)+(y-180)*(y-180)<28500)g.fillCircle(x,y,i%11==0?1:0,i%3?0x212a:0x4a52);
  }
  g.drawCircle(180,180,174,0x194b);g.drawCircle(180,180,169,0x1129);
  arc(g,174,-1.7f,-.1f,accent,1);arc(g,174,1.45f,2.9f,accent,1);
  for(int i=0;i<60;i++) {
    float a=i*6.2831853f/60;int r=i%5?165:160;
    g.drawLine(180+cosf(a)*r,180+sinf(a)*r,180+cosf(a)*167,180+sinf(a)*167,i%5?0x212a:SP_DIM);
  }
  float a=now/18000.f;g.fillCircle(180+cosf(a)*174,180+sinf(a)*174,3,accent);
}
inline bool christmas(time_t epoch) {
  struct tm d={};localtime_r(&epoch,&d);
  return epoch>=1700000000&&d.tm_mon==11&&d.tm_mday<=26;
}
inline void christmasBackdrop(Arduino_GFX& g,uint32_t now,bool trees=true) {
  g.draw16bitRGBBitmap(0,0,XMAS_BACKGROUND,360,360);
  // Sparse slow snow stays outside the text column.
  for(int i=0;i<14;i++){int x=(i*83+19)%354+3,y=(i*61+int(now/(120+i*5)))%354+3;
    if(x<45||x>315)g.fillCircle(x,y,i%7==0?1:0,0xdefb);}
}
inline void scaledPhoto(Arduino_GFX& g,const uint16_t* pixels,int source,int x,int y,int w,int h) {
  uint16_t line[360];
  for(int row=0;row<h;row++){
    for(int col=0;col<w;col++)line[col]=pixels[(row*source/h)*source+col*source/w];
    g.draw16bitRGBBitmap(x,y+row,line,w,1);
  }
}
inline void photoAdvent(Arduino_GFX& g,int day,uint32_t age) {
  day=std::max(1,std::min(24,day));
  g.draw16bitRGBBitmap(0,0,XMAS_CALENDAR,360,360);
  int x=70,y=70,size=220;
  g.fillRoundRect(x-6,y-6,size+12,size+12,3,0x3101);
  scaledPhoto(g,XMAS_DAYS[day-1],120,x,y,size,size);
  float t=std::max(0.f,std::min(1.f,(float(age)-650.f)/1900.f));t=t*t*(3-2*t);
  int flap=std::max(0,int(size*cosf(t*1.5707963f)));
  if(flap){
    scaledPhoto(g,XMAS_DOOR,120,x,y,flap,size);
    g.drawRoundRect(x,y,flap,size,0,SP_GOLD);
    if(flap>35){char n[4];snprintf(n,sizeof n,"%d",day);g.setFont(&FreeSansBold24pt7b);g.setTextColor(SP_WHITE);g.setCursor(x+flap/2-13,y+size/2+17);g.print(n);}
  }else {char n[8];snprintf(n,sizeof n,"%d",day);label(g,n,44,2,SP_WHITE,80);}
}
inline void sprite(Arduino_GFX& g,const uint16_t* rgb,const uint8_t* alpha,int w,int h,int x,int y) {
  for(int row=0;row<h;row++)for(int col=0;col<w;col++)
    if(alpha[row*w+col]>128)g.drawPixel(x+col,y+row,rgb[row*w+col]);
}
inline void realisticMoon(Arduino_GFX& g,float phase,uint32_t age) {
  float angle=phase*6.2831853f,sx=sinf(angle),sz=-cosf(angle);
  for(int y=0;y<MOON_H;y++)for(int x=0;x<MOON_W;x++){
    int i=y*MOON_W+x;if(MOON_A[i]<128)continue;
    float nx=(x-96)/88.f,ny=(y-96)/88.f,r=nx*nx+ny*ny;
    float light=nx*sx+sqrtf(std::max(0.f,1-r))*sz;
    float shade=light>0?.30f+.70f*sqrtf(light):.075f;
    uint16_t c=MOON_RGB[i];int red=int(((c>>11)&31)*shade),green=int(((c>>5)&63)*shade),blue=int((c&31)*shade);
    g.drawPixel(84+x,55+y,(red<<11)|(green<<5)|blue);
  }
  float t=(age%18000)/5500.f;
  if(t<=1.f){int x=-160+int(t*680),y=135-int(14*sinf(t*3.14159f));
    sprite(g,SLEIGH_RGB,SLEIGH_A,SLEIGH_W,SLEIGH_H,x,y);
  }
}
inline void heart(Arduino_GFX& g,int x,int y,uint16_t c,int r=14) {
  g.fillCircle(x-r/2,y,r,c);g.fillCircle(x+r/2,y,r,c);
  g.fillTriangle(x-r*3/2,y,x+r*3/2,y,x,y+r*2,c);
}
inline void bunny(Arduino_GFX& g,uint32_t now) {
  g.fillEllipse(170,137,10,36,SP_WHITE);g.fillEllipse(197,132,10,38,SP_WHITE);
  g.fillEllipse(170,137,4,25,SP_PINK);g.fillEllipse(197,132,4,26,SP_PINK);
  g.fillEllipse(183,205,44,46,SP_WHITE);g.fillEllipse(183,173,39,33,SP_WHITE);
  g.fillCircle(169,170,3,SP_NAVY);g.fillCircle(197,170,3,SP_NAVY);
  g.fillTriangle(180,178,187,178,184,183,SP_PINK);
  g.fillCircle(157,181,5,0xfcb9);g.fillCircle(208,181,5,0xfcb9);
  int wave=int(8*sinf(now/240.f));g.drawLine(215,208,241+wave,178,SP_PINK);g.fillCircle(241+wave,178,8,SP_WHITE);
  g.fillEllipse(163,245,17,7,SP_PINK);g.fillEllipse(204,245,17,7,SP_PINK);
}
inline void paragraph(Arduino_GFX& g,const std::string& text,int y,uint16_t c=SP_WHITE) {
  std::string word,line;int row=0;
  for(size_t i=0;i<=text.size();i++) {
    char ch=i==text.size()?' ':text[i];
    if(ch==' '||ch=='\n') {
      if(line.size()+word.size()>29){label(g,line,y+row*24,1,c,270);line="";if(++row>=4)return;}
      if(!line.empty())line+=' ';line+=word;word="";
      if(ch=='\n'){label(g,line,y+row*24,1,c,270);line="";if(++row>=4)return;}
    }else word+=ch;
  }
  if(!line.empty())label(g,line,y+row*24,1,c,270);
}
inline bool adventActive(time_t epoch){struct tm local={};localtime_r(&epoch,&local);return epoch>=1700000000&&local.tm_mon==11&&local.tm_mday<=24;}
inline int dashboardPages(time_t epoch) {return 3+(adventActive(epoch)?1:0)+(christmas(epoch)?2:0);}
inline int dashboardPages(time_t epoch,bool calendar){return dashboardPages(epoch)+(calendar?1:0);}
inline int dashboardPages(time_t epoch,bool calendar,bool photos){return dashboardPages(epoch,calendar)+(photos?1:0);}
inline int dashboardPageAt(time_t epoch,uint32_t now,bool calendar,bool photos=false){
  int pages=dashboardPages(epoch,calendar,photos);
  return int(now/15000)%pages;
}
inline int sleepsUntilChristmas(time_t epoch){
  struct tm now={};localtime_r(&epoch,&now);struct tm target=now;
  if(now.tm_mon==11&&now.tm_mday>25)target.tm_year++;
  target.tm_mon=11;target.tm_mday=25;target.tm_hour=12;target.tm_min=target.tm_sec=0;target.tm_isdst=-1;
  now.tm_hour=12;now.tm_min=now.tm_sec=0;now.tm_isdst=-1;
  return std::max(0,int(difftime(mktime(&target),mktime(&now))/86400.+.5));
}
inline void baubleText(Arduino_GFX& g,const char* value,bool large=true){
  // Glass body centre is (83,100) within the sprite, excluding cap/thread.
  int16_t x1,y1;uint16_t w,h;
  g.setFont(large?&FreeSansBold24pt7b:&FreeSansBold12pt7b);g.setTextSize(1);
  g.getTextBounds(value,0,0,&x1,&y1,&w,&h);
  g.setTextColor(0xffbb);g.setCursor(180-int(w)/2-x1,153-int(h)/2-y1);g.print(value);
}
inline void baubleTwinkle(Arduino_GFX& g,uint32_t now){
  // Only the rim glints animate; the central text area remains untouched.
  static const int points[][2]={{128,133},{219,118},{233,170},{157,200}};
  for(int i=0;i<4;i++){
    float pulse=.5f+.5f*sinf(now/1300.f+i*1.9f);pulse=pulse*pulse*pulse*pulse;
    for(int axis=0;axis<2;axis++)for(int d=-3;d<=3;d++){
      if(axis==1&&d==0)continue;
      int x=points[i][0]+(axis==0?d:0),y=points[i][1]+(axis==1?d:0);
      int u=x-(180-BAUBLE_W/2),v=y-53;
      if(u<0||u>=BAUBLE_W||v<0||v>=BAUBLE_H)continue;
      int index=v*BAUBLE_W+u;if(BAUBLE_A[index]<128)continue;
      uint16_t base=BAUBLE_RGB[index];float a=pulse*(d==0?.9f:.55f/(abs(d)));
      int r=((base>>11)&31),green=(base>>5)&63,b=base&31;
      r+=int((31-r)*a);green+=int((59-green)*a);b+=int((23-b)*a);
      g.drawPixel(x,y,uint16_t((r<<11)|(green<<5)|b));
    }
  }
}
inline void christmasCountdown(Arduino_GFX& g,time_t epoch,uint32_t now=0){
  int sleeps=sleepsUntilChristmas(epoch);char n[12];snprintf(n,sizeof n,"%d",sleeps);
  // Photographic ruby glass with warm window and fairy-light reflections.
  sprite(g,BAUBLE_RGB,BAUBLE_A,BAUBLE_W,BAUBLE_H,180-BAUBLE_W/2,53);
  baubleTwinkle(g,now);
  if(sleeps){baubleText(g,n);label(g,sleeps==1?"sleep until":"sleeps until",254,2,0xff7a,230);}
  else {baubleText(g,"Merry",false);}
  label(g,"Christmas",290,3,0xff7a,275);
  for(int side=0;side<2;side++){
    int x=side?267:57,y=210;
    g.fillRoundRect(x,y,35,31,3,side?0x1ac8:0x9005);
    g.fillRect(x+15,y,5,31,SP_GOLD);g.fillRect(x,y+9,35,4,SP_GOLD);
    g.fillEllipse(x+11,y-3,7,4,SP_GOLD);g.fillEllipse(x+24,y-3,7,4,SP_GOLD);
  }
}
inline void christmasQuote(Arduino_GFX& g,time_t epoch){
  struct Quote { const char* text; const char* author; };
  // Public-domain excerpts; sources in docs/CHRISTMAS-QUOTES.md.
  static const Quote quotes[]={
    {"I will honour Christmas in my heart, and try to keep it all the year.","Charles Dickens"},
    {"Love came down at Christmas, Love all lovely, Love Divine;","Christina Rossetti"},
    {"We'll keep our Christmas merry still.","Walter Scott"},
    {"I heard the bells on Christmas Day","H. W. Longfellow"},
    {"Love shall be our token; Love be yours and love be mine,","Christina Rossetti"},
    {"Heap on more wood! - the wind is chill; But let it whistle as it will,","Walter Scott"},
    {"Love was born at Christmas, Star and Angels gave the sign.","Christina Rossetti"},
    {"On Christmas eve the bells were rung;","Walter Scott"}
  };
  struct tm local={};localtime_r(&epoch,&local);
  const auto& quote=quotes[std::max(0,local.tm_mday-1) % (sizeof quotes/sizeof quotes[0])];
  g.fillRoundRect(38,99,284,167,14,0x0123);
  label(g,"\"",108,3,SP_GOLD,60);
  paragraph(g,quote.text,143,0xff7a);
  g.drawLine(130,235,230,235,SP_GOLD);
  label(g,quote.author,255,1,SP_GOLD,260);
}
inline uint16_t areciboColour(int row){return row<5?SP_WHITE:row<11?SP_PINK:row<29?0x87f0:row<45?SP_CYAN:row<58?0xfc6e:row<65?SP_GOLD:0x67fd;}
inline void renderArecibo(Arduino_GFX& g,uint32_t now){
  label(g,"HELLO, UNIVERSE",55,2,SP_CYAN,250);
  label(g,"ARECIBO / 16 NOV 1974",74,1,SP_DIM,255);
  int head=int(areciboScroll(now))-22;
  // A crisp, full-width 23-column viewport. The miniature retains the whole message.
  g.drawRoundRect(82,79,196,212,12,0x19ca);
  for(int y=0;y<26;y++)for(int x=0;x<23;x++){
    int source=head+y;if(areciboBit(x,source))g.fillRoundRect(88+x*8,82+y*8,6,6,1,areciboColour(source));
  }
  for(int y=0;y<73;y++)for(int x=0;x<23;x++)if(areciboBit(x,y))g.fillRect(44+x,135+y,1,1,areciboColour(y));
  g.drawRoundRect(41,135+std::max(0,head),29,std::max(1,std::min(73,head+26)-std::max(0,head)),0,SP_CYAN);
  float a=now/1800.f;g.fillCircle(298+int(cosf(a)*10),184+int(sinf(a)*10),3,SP_GOLD);
  g.drawCircle(298,184,13,0x19ca);
  int middle=head+13;
  const char* section=middle<0?"A MESSAGE FROM EARTH":middle<5?"NUMBERS":middle<11?"THE ELEMENTS OF LIFE":middle<29?"BUILDING BLOCKS":middle<45?"OUR DNA":middle<58?"HUMANKIND":middle<65?"OUR SOLAR SYSTEM":"THE ARECIBO TELESCOPE";
  label(g,section,309,1,SP_WHITE,240);label(g,"1,679 BITS / M13",332,1,SP_DIM,200);
}
inline void renderCalendar(Arduino_GFX& g,const Snapshot& s,time_t epoch){
  const uint16_t highlight=christmas(epoch)?0xf5ea:SP_CYAN;

  struct tm local={};localtime_r(&epoch,&local);char date[32];strftime(date,sizeof date,"%a %d %B",&local);
  label(g,date,75,2,SP_WHITE,250);
  // Calendar-day arithmetic keeps the strip correct across UK daylight saving changes.
  for(int i=0;i<7;i++){
    struct tm day=local;day.tm_hour=12;day.tm_mday+=i;day.tm_isdst=-1;time_t stamp=mktime(&day);
    struct tm d={};localtime_r(&stamp,&d);int x=69+i*37;
    if(!i)g.fillRoundRect(x-16,89,33,43,8,christmas(epoch)?0x5143:0x1168);
    char b[8];strftime(b,sizeof b,"%a",&d);g.setFont(&FreeSans9pt7b);g.setTextSize(1);g.setTextColor(i?SP_DIM:highlight);g.setCursor(x-14,105);g.print(b);
    snprintf(b,sizeof b,"%d",d.tm_mday);g.setCursor(x-10,126);g.print(b);
  }
  if(!s.calendarAvailable){label(g,"Calendar unavailable",205,2,SP_DIM,280);label(g,"Waiting for calendar sync",237,1,highlight,275);return;}
  int row=0;
  for(const auto& e:s.calendar){
    if(e.end<=epoch)continue;if(row>=3)break;
    time_t start=e.start,end=e.end;struct tm a={},b={};localtime_r(&start,&a);localtime_r(&end,&b);
    char when[56];
    if(e.allDay)strftime(when,sizeof when,"%a %d / All day",&a);
    else {char begin[24],finish[12];strftime(begin,sizeof begin,"%a %d / %H:%M",&a);strftime(finish,sizeof finish,"%H:%M",&b);snprintf(when,sizeof when,"%s - %s",begin,finish);}
    int y=144+row*56;uint16_t c=e.start<=epoch?SP_GOLD:highlight;
    g.fillRoundRect(46,y,268,51,10,0x0123);
    g.drawRoundRect(46,y,268,51,10,SP_DIM);g.fillRoundRect(47,y+7,3,35,1,c);
    label(g,when,y+17,1,c,245);label(g,e.title,y+40,2,SP_WHITE,246);row++;
  }
  if(!row)label(g,"Clear skies ahead",215,2,SP_WHITE,280);

}
inline void render(Arduino_GFX& g,const Presentation& p,const Snapshot& s,uint32_t now,int page,bool configured,const std::string& ip,bool muted,bool demo) {
  static int previousPage=-1;static uint32_t pageStarted=0;
  int key=p.view==View::Idle?page:-1;
  if(key!=previousPage){previousPage=key;pageStarted=now;}
  uint16_t accent=p.partner?SP_PINK:p.priority?0xf986:p.kind=="ring_group"?0xab7f:p.kind=="internal"?SP_GOLD:SP_CYAN;
  if(p.view==View::Idle&&christmas(time(nullptr)))christmasBackdrop(g,now,!(s.calendarEnabled&&page==dashboardPages(time(nullptr))));
  else backdrop(g,now,accent);
  if(p.view==View::Ringing||p.view==View::Call) {
    label(g,p.partner&&p.view==View::Ringing?"INCOMING TRANSMISSION":p.body,61,1,accent,240);
    if(p.partner) {
      label(g,p.title,101,3,SP_PINK);bunny(g,now);label(g,p.subtitle,282,2,SP_WHITE);
      if(p.view==View::Call){char b[24];snprintf(b,sizeof b,"%02lu:%02lu",(unsigned long)p.seconds/60,(unsigned long)p.seconds%60);label(g,b,314,2,SP_PINK);}
      heart(g,103,205,SP_PINK,8);heart(g,265,134,SP_PINK,7);
    }else {
      // Orbiting signal rings leave room for large caller text inside the circle.
      arc(g,140,-.8f+now/1500.f,.3f+now/1500.f,accent,2);
      label(g,p.title,154,3,SP_WHITE,280);label(g,p.subtitle,206,2,accent,290);
      if(p.view==View::Call){char b[30];snprintf(b,sizeof b,"%02lu:%02lu",(unsigned long)p.seconds/60,(unsigned long)p.seconds%60);label(g,b,270,3,SP_WHITE);}
      else {g.drawRoundRect(78,243,204,40,15,accent);label(g,"BOOT TO SILENCE",270,1,accent,190);}
    }
    if(!(p.partner&&p.view==View::Call))label(g,p.priority?"PRIORITY":p.kind=="queue"?"QUEUE":p.kind=="ring_group"?"RING GROUP":p.view==View::Call?"SPACEAGON LINK":"INCOMING CALL",316,1,accent,200);
  }else if(p.view==View::Notice) {
    label(g,p.priority?"PRIORITY SIGNAL":"INCOMING SIGNAL",64,1,accent,240);
    g.drawCircle(180,100,18,accent);label(g,p.priority?"!":"i",108,2,accent,40);
    label(g,p.title,153,2,SP_WHITE,280);paragraph(g,p.body,190);
    if(p.progress>=0){g.drawRoundRect(67,284,226,12,5,SP_DIM);g.fillRoundRect(69,286,222*p.progress/100,8,3,accent);}
    label(g,p.priority?"HOLD BOOT TO CLEAR":"BOOT TO SILENCE",322,1,accent,220);
  }else if(p.view==View::Offline) {
    label(g,"SPACEPORT",84,2,SP_CYAN);g.drawCircle(180,156,29,SP_DIM);g.drawLine(158,177,202,135,SP_GOLD);
    label(g,configured?(time(nullptr)<1700000000?"SYNCING TIME":"LINK LOST"):"USB SETUP",227,2,SP_WHITE);
    label(g,configured?"Checking Wi-Fi / server":"Run provision.py on your PC",258,1,SP_DIM);
    label(g,"AUDIO FAIL-SAFE ACTIVE",300,1,SP_GOLD,240);
  }else {
    time_t epoch=time(nullptr);struct tm local={};localtime_r(&epoch,&local);
    if(s.calendarEnabled&&page==dashboardPages(epoch)) {
      renderCalendar(g,s,epoch);

    }else if(page==0) {
      const uint16_t cream=christmas(epoch)?0xff7a:SP_WHITE,gold=christmas(epoch)?0xf5ec:SP_CYAN;
      if(s.weather){
        bool wet=s.condition.find("rain")!=std::string::npos||s.condition.find("Rain")!=std::string::npos||s.condition.find("Drizzle")!=std::string::npos;
        sprite(g,wet?RAIN_RGB:SUN_RGB,wet?RAIN_A:SUN_A,176,176,92,48);
        g.fillRoundRect(62,214,236,115,12,0x0123);
        char b[20];snprintf(b,sizeof b,"%.0f C",s.temperature);label(g,b,260,3,cream);
        label(g,s.condition,292,2,cream,260);label(g,s.rain,318,1,gold,250);
      }else label(g,"Weather unavailable",216,2,cream);
    }else if(page==1) {
      const uint16_t cream=christmas(epoch)?0xff7a:SP_WHITE,gold=christmas(epoch)?0xf5ec:SP_CYAN;
      sprite(g,RAIN_RGB,RAIN_A,176,176,92,56);
      g.fillRoundRect(48,239,264,83,12,0x0123);
      label(g,s.weather?s.rain:"Forecast unavailable",276,2,cream,245);
      label(g,"Next hour",307,1,gold,220);
    }else if(page==2) {
      const uint16_t cream=christmas(epoch)?0xff7a:SP_WHITE,gold=christmas(epoch)?0xf5ec:SP_CYAN;
      if(epoch<1700000000)label(g,"Waiting for time",200,2,cream);
      else {
        float phase=fmod((double(epoch)-947182440.0)/2551442.88,1.0);if(phase<0)phase+=1;
        realisticMoon(g,phase,now-pageStarted);
        float illum=(1-cosf(phase*6.2831853f))/2;
        g.fillRoundRect(55,252,250,65,12,0x0123);
        char text[40];snprintf(text,sizeof text,"%.0f%% illuminated",illum*100);label(g,text,278,2,cream);
        label(g,phase<.5f?"Waxing":"Waning",306,1,gold);
      }
    }else if(adventActive(epoch)&&page==3){
      photoAdvent(g,local.tm_mday,now-pageStarted);
    }else if(christmas(epoch)&&page==3+(adventActive(epoch)?1:0)){
      christmasCountdown(g,epoch,now);
    }else if(christmas(epoch)&&page==4+(adventActive(epoch)?1:0)){
      christmasQuote(g,epoch);
    }else {
      label(g,"Photo frame",190,2,SP_GOLD,240);

    }
  }
  if(demo)label(g,"DEMO",343,1,SP_GOLD,90);
  else if(muted)label(g,"MUTED",343,1,SP_GOLD,90);

}
inline void renderWelcome(Arduino_GFX& g,uint32_t now){
  g.fillScreen(SP_NAVY);
  for(int i=0;i<12;i++)g.fillCircle(50+(i*47)%260,65+(i*31)%210,1,SP_DIM);
  g.drawCircle(180,165,36,SP_CYAN);g.fillCircle(170,155,23,0x1168);g.fillCircle(163,148,10,0x2290);
  for(int i=0;i<48;i++){
    float a=i*6.2831853f/48,b=(i+1)*6.2831853f/48;
    g.drawLine(180+int(cosf(a)*83),165+int(sinf(a)*29),180+int(cosf(b)*83),165+int(sinf(b)*29),SP_CYAN);
  }
  float angle=now/650.f;int x=180+int(cosf(angle)*83),y=165+int(sinf(angle)*29);
  g.fillTriangle(x,y-10,x-7,y+7,x+7,y+7,SP_GOLD);
  label(g,"WELCOME BACK",280,2,SP_WHITE,285);
}

}
