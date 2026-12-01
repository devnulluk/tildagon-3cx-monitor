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
inline void photoAdvent(Arduino_GFX& g,int day,uint32_t age) {
  day=std::max(1,std::min(24,day));
  g.draw16bitRGBBitmap(0,0,XMAS_CALENDAR,360,360);
  g.setFont(&FreeSans9pt7b);g.setTextSize(1);
  for(int i=0;i<24;i++){
    int x=63+(i%6)*47,y=56+(i/6)*53;
    g.drawRoundRect(x-20,y-22,40,44,2,0xbcae);
    char n[4];snprintf(n,sizeof n,"%d",i+1);
    g.setTextColor(0x2943);g.setCursor(x-8,y+6);g.print(n);
    g.setTextColor(SP_WHITE);g.setCursor(x-9,y+5);g.print(n);
  }
  int x=120,y=174,size=120;
  g.fillRoundRect(x-7,y-7,size+14,size+14,3,0x3101);
  g.draw16bitRGBBitmap(x,y,XMAS_DAYS[day-1],size,size);
  float t=std::max(0.f,std::min(1.f,(float(age)-650.f)/1900.f));t=t*t*(3-2*t);
  int flap=std::max(0,int(size*cosf(t*1.5707963f)));
  if(flap){
    uint16_t line[120];
    for(int row=0;row<size;row++){
      for(int col=0;col<flap;col++)line[col]=XMAS_DOOR[row*120+col*120/flap];
      g.draw16bitRGBBitmap(x,y+row,line,flap,1);
    }
    g.drawRoundRect(x,y,flap,size,0,SP_GOLD);
    if(flap>35){char n[4];snprintf(n,sizeof n,"%d",day);g.setFont(&FreeSansBold24pt7b);g.setTextColor(SP_WHITE);g.setCursor(x+flap/2-13,y+75);g.print(n);}
  }
  char n[8];snprintf(n,sizeof n,"%d",day);label(g,n,329,2,SP_WHITE,80);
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
inline int dashboardPages(time_t epoch) {struct tm local={};localtime_r(&epoch,&local);return epoch>=1700000000&&local.tm_mon==11&&local.tm_mday<=24?6:5;}
inline int dashboardPages(time_t epoch,bool calendar){return dashboardPages(epoch)+(calendar?1:0);}
inline int dashboardPageAt(time_t epoch,uint32_t now,bool calendar){
  int pages=dashboardPages(epoch,calendar);uint32_t offset=now%(pages*15000+15000);
  for(int i=0;i<pages;i++){uint32_t duration=i==4?30000:15000;if(offset<duration)return i;offset-=duration;}
  return 0;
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

  struct tm local={};localtime_r(&epoch,&local);char date[32];strftime(date,sizeof date,"%a %d %B",&local);
  label(g,date,75,2,SP_WHITE,250);
  // Calendar-day arithmetic keeps the strip correct across UK daylight saving changes.
  for(int i=0;i<7;i++){
    struct tm day=local;day.tm_hour=12;day.tm_mday+=i;day.tm_isdst=-1;time_t stamp=mktime(&day);
    struct tm d={};localtime_r(&stamp,&d);int x=69+i*37;
    if(!i)g.fillRoundRect(x-16,89,33,43,8,0x1168);
    char b[8];strftime(b,sizeof b,"%a",&d);g.setFont(&FreeSans9pt7b);g.setTextSize(1);g.setTextColor(i?SP_DIM:SP_CYAN);g.setCursor(x-14,105);g.print(b);
    snprintf(b,sizeof b,"%d",d.tm_mday);g.setCursor(x-10,126);g.print(b);
  }
  if(!s.calendarAvailable){label(g,"Calendar unavailable",205,2,SP_DIM,280);label(g,"Waiting for calendar sync",237,1,SP_CYAN,275);return;}
  int row=0;
  for(const auto& e:s.calendar){
    if(e.end<=epoch)continue;if(row>=3)break;
    time_t start=e.start,end=e.end;struct tm a={},b={};localtime_r(&start,&a);localtime_r(&end,&b);
    char when[56];
    if(e.allDay)strftime(when,sizeof when,"%a %d / All day",&a);
    else {char begin[24],finish[12];strftime(begin,sizeof begin,"%a %d / %H:%M",&a);strftime(finish,sizeof finish,"%H:%M",&b);snprintf(when,sizeof when,"%s - %s",begin,finish);}
    int y=144+row*56;uint16_t c=e.start<=epoch?SP_GOLD:SP_CYAN;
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
    }else if(page==4) {
      renderArecibo(g,now);
    }else if(page==0) {
      if(christmas(epoch))g.fillRoundRect(64,248,232,57,9,0x0123);

      if(s.weather){g.fillCircle(180,116,23,SP_GOLD);for(int i=0;i<8;i++){float a=i*.785398f;g.drawLine(180+cosf(a)*30,116+sinf(a)*30,180+cosf(a)*40,116+sinf(a)*40,SP_GOLD);}
        char b[20];snprintf(b,sizeof b,"%.0f C",s.temperature);label(g,b,208,3,SP_WHITE);label(g,s.condition,242,2,SP_DIM);label(g,s.rain,289,1,SP_CYAN,280);
      }else {label(g,"Weather unavailable",201,2,SP_DIM);label(g,"No forecast is guessed",242,1,SP_DIM);}
    }else if(page==1) {
      if(christmas(epoch))g.fillRoundRect(48,239,264,48,9,0x0123);

      g.fillCircle(153,132,27,SP_DIM);g.fillCircle(190,118,35,SP_DIM);g.fillCircle(217,139,23,SP_DIM);g.fillRoundRect(127,137,112,24,10,SP_DIM);
      for(int i=0;i<8;i++){int x=131+i*14,y=177+int((now/24+i*17)%58);g.drawLine(x,y,x-5,y+10,SP_CYAN);}
      label(g,s.weather?s.rain:"Forecast unavailable",264,2,SP_CYAN,285);

    }else if(page==2) {
      if(christmas(epoch))g.fillRoundRect(52,247,256,65,9,0x0123);

      if(epoch<1700000000){label(g,"Waiting for time",200,2,SP_DIM);}
      else {
        float phase=fmod((double(epoch)-947182440.0)/2551442.88,1.0);if(phase<0)phase+=1;
        float angle=phase*6.2831853f,illum=(1-cosf(angle))/2;
        // Sphere illumination: project the terminator per scanline.
        for(int y=-66;y<=66;y++){int edge=int(sqrtf(66*66-y*y));int term=int(edge*cosf(angle));
          int left=phase<.5f?term:-edge,right=phase<.5f?edge:-term;
          g.drawLine(180-edge,162+y,180+edge,162+y,0x18e6);
          if(right>=left)g.drawLine(180+left,162+y,180+right,162+y,0xc638);
        }
        g.drawCircle(180,162,67,SP_DIM);char text[40];snprintf(text,sizeof text,"%.0f%% illuminated",illum*100);label(g,text,271,2,SP_WHITE);
        label(g,phase<.5f?"WAXING":"WANING",300,1,SP_CYAN);
      }
    }else if(page==3) {

      // Calendar activity windows from the existing badge's IMO catalogue.
      struct Shower {const char* name;int start,end;};
      static const Shower showers[]={{"Quadrantids",1228,112},{"Lyrids",414,430},{"Eta Aquariids",419,528},{"S. Delta Aquariids",712,823},{"Perseids",717,824},{"Draconids",1006,1010},{"Orionids",1002,1107},{"S. Taurids",920,1120},{"N. Taurids",1020,1210},{"Leonids",1106,1130},{"Geminids",1204,1220},{"Ursids",1217,1223}};
      int day=(local.tm_mon+1)*100+local.tm_mday,row=0;
      for(int i=0;i<5;i++){float t=fmodf(now/1500.f+i*.21f,1.f);int x=270-t*180,y=85+t*95+i*7;g.drawLine(x,y,x+25,y-14,SP_CYAN);}
      if(epoch<1700000000)label(g,"Waiting for time",242,2,SP_DIM);
      else {for(const auto& shower:showers){bool active=shower.start>shower.end?(day>=shower.start||day<=shower.end):(day>=shower.start&&day<=shower.end);
        if(active&&row<3){label(g,shower.name,226+row*28,2,SP_WHITE,285);row++;}}
        if(!row)label(g,"Quiet catalogue window",250,2,SP_DIM,285);
      }

    }else {

      if(epoch>=1700000000&&local.tm_mon==11&&local.tm_mday<=24)photoAdvent(g,local.tm_mday,now-pageStarted);
      else label(g,"Returns in December",200,2,SP_GOLD,280);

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
