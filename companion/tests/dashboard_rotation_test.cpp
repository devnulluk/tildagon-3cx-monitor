#include <time.h>
#ifdef _WIN32
inline tm* localtime_r(const time_t* t,tm* out){localtime_s(out,t);return out;}
#endif
#include "ui.h"
#include <cassert>
int main(){
 tm d={};d.tm_year=126;d.tm_mon=11;d.tm_mday=1;d.tm_hour=12;time_t december=mktime(&d);
 assert(spaceport::dashboardPages(december)==4);
 assert(spaceport::dashboardPages(december,true)==5);
 for(unsigned i=0;i<75000;i+=100){int p=spaceport::dashboardPageAt(december,i,true);assert(p>=0&&p<5);assert(p==int(i/15000));}
 d.tm_mon=10;time_t november=mktime(&d);
 assert(spaceport::dashboardPages(november)==3);
 assert(spaceport::dashboardPages(november,true)==4);
}
