#pragma once
#include <string>
namespace spaceport {
inline std::string audioCachePath(const std::string& id){
 if(id.size()!=64||id.find_first_not_of("0123456789abcdef")!=std::string::npos)return "";
 static const char alphabet[]="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
 auto hex=[](char c){return c<='9'?c-'0':c-'a'+10;};
 std::string path="/r/";unsigned bits=0;int count=0;
 for(size_t i=0;i<64;i+=2){bits=(bits<<8)|unsigned(hex(id[i])*16+hex(id[i+1]));count+=8;
  while(count>=6){count-=6;path+=alphabet[(bits>>count)&63];}}
 if(count)path+=alphabet[(bits<<(6-count))&63];
 path.insert(3+21,"/");
 return path; // Components <=22 chars; mount plus temporary path stays under64.
}
}
