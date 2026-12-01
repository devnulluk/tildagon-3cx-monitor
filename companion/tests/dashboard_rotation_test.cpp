#include <time.h>
#ifdef _WIN32
inline tm* localtime_r(const time_t* t,tm* out){localtime_s(out,t);return out;}
#endif
#include "ui.h"
#include <cassert>
int main(){
 tm d={};d.tm_year=126;d.tm_mon=11;d.tm_mday=1;d.tm_hour=12;time_t december=mktime(&d);
 assert(spaceport::dashboardPages(december)==6);
 assert(spaceport::dashboardPages(december,true)==7);
 for(unsigned i=0;i<120000;i+=100){int p=spaceport::dashboardPageAt(december,i,true,true);assert(p>=0&&p<8);assert(p==int(i/15000));}
 assert(spaceport::sleepsUntilChristmas(december)==24);
 d.tm_mday=24;assert(spaceport::sleepsUntilChristmas(mktime(&d))==1);
 d.tm_mday=25;assert(spaceport::sleepsUntilChristmas(mktime(&d))==0);
 assert(spaceport::dashboardPages(mktime(&d))==5);
 d.tm_mday=1;
 d.tm_mon=10;time_t november=mktime(&d);
 assert(spaceport::dashboardPages(november)==3);
 assert(spaceport::dashboardPages(november,true)==4);
}
