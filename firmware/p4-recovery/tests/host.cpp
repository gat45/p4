#include <cstdio>
#include <cstring>
#include <cstdint>
#include "mbedtls/sha256.h"
extern "C" void mbedtls_platform_zeroize(void* p,size_t n) {
 volatile unsigned char* b=(volatile unsigned char*)p; while(n--) *b++=0;
}
#pragma pack(push,1)
struct esp_image_header_t { uint8_t magic,segment_count,dummy[10]; uint16_t chip_id; uint8_t min_chip_rev; uint16_t min_chip_rev_full,max_chip_rev_full; uint8_t reserved[4],hash_appended; };
struct esp_image_segment_header_t {uint32_t addr,data_len;};
struct esp_app_desc_t {uint32_t magic_word; uint8_t reserved[12];char version[32],project_name[32];uint8_t rest[176];};
#pragma pack(pop)
constexpr int ESP_CHIP_ID_ESP32P4=18,ESP_IMAGE_HEADER_MAGIC=233;
constexpr uint32_t ESP_APP_DESC_MAGIC_WORD=0xabcd5432;

#include <string>
#include <vector>
#include <memory>
#include <algorithm>
#include <cassert>
#include <sys/stat.h>
constexpr int ESP_OK=0,ESP_IMAGE_VERIFY=1,ESP_PARTITION_TYPE_APP=0,ESP_PARTITION_SUBTYPE_APP_OTA_0=16,ESP_PARTITION_SUBTYPE_APP_FACTORY=0;
struct esp_partition_t {uint32_t address,size,subtype;const char*label="test";};
struct esp_partition_pos_t {uint32_t address,size;};
struct esp_image_metadata_t {esp_image_header_t image;uint32_t image_len;};
constexpr int ESP_PARTITION_TYPE_DATA=1, ESP_PARTITION_SUBTYPE_DATA_OTA=0, ESP_ERR_IMAGE_INVALID=-1;
esp_partition_t slot={0x1a0000,0xd80000,16},factory={0x20000,0x180000,0},ota={0xf000,0x2000,0};
using esp_partition_subtype_t=int;
esp_partition_t journal={0x12000,4096,64};
int count=1;
int esp_ota_get_app_partition_count(){return count;}
const esp_partition_t* esp_ota_get_running_partition(){return &factory;}
const esp_partition_t* esp_partition_find_first(int type,int t,const char*){
 if(type==1) return t==64?&journal:&ota;
 assert(t==16); return &slot;
}
std::vector<uint8_t> flash(16777216,255);
int erases=0;
int esp_partition_read(const esp_partition_t*p,size_t off,void*data,size_t n){
 assert(off+n<=p->size);memcpy(data,&flash[p->address+off],n);return ESP_OK;
}
bool tear=false;
int esp_partition_erase_range(const esp_partition_t *p,size_t off,size_t n){
 assert(p==&journal && off==0 && n==4096);
 memset(flash.data()+p->address,255,n);return 0;
}
int esp_partition_write(const esp_partition_t *p,size_t off,const void* bytes,size_t n){
 assert(p==&journal && off==0 && n<=4096);
 for(size_t i=0;i<(tear?n/2:n);++i)flash[p->address+i]&=static_cast<const uint8_t*>(bytes)[i];
 return 0;
}
int esp_image_verify(int,const esp_partition_pos_t*p,esp_image_metadata_t*m){
 auto b=&flash[p->address];memcpy(&m->image,b,24);
 if(b[0]!=233||b[1]>16)return -1;
 size_t pos=24;
 for(int i=0;i<b[1];i++){
  if(pos+8>p->size)return -1;
  uint32_t n;memcpy(&n,b+pos+4,4);pos+=n+8;
 }
 size_t n=(pos/16+1)*16;if(n+32>p->size)return -1;
 m->image_len=n+32;
 uint8_t hash[32];mbedtls_sha256(b,n,hash,0);
 return memcmp(hash,b+n,32)?-1:0;
}
std::string status;
void SetProgress(const char*s,int){status=s;}

#include <filesystem>
#include <fstream>
namespace fs=std::filesystem;
constexpr char kFirmwareDir[]=".";
using esp_ota_handle_t=int;
size_t offset,limit,cut=SIZE_MAX;
bool corrupt=false;
int boots=0;
int esp_ota_set_boot_partition(const esp_partition_t *p){
 assert(p==&slot); ++boots; return ESP_OK;
}
int esp_ota_begin(const esp_partition_t *p,size_t n,int *h){
 assert(p==&slot && n<=slot.size);
 ++erases; memset(flash.data()+p->address,255,(n+4095)&~size_t(4095));
 offset=0;limit=n;*h=1;return 0;
}
int esp_ota_write(int h,const void *data,size_t n){
 assert(h==1 && offset+n<=limit);
 if(offset>=cut) return -1;
 memcpy(flash.data()+slot.address+offset,data,n);offset+=n;return 0;
}
int esp_ota_end(int){
 assert(offset==limit);
 if(corrupt)flash[slot.address+300]^=1;
 return 0;
}
void esp_ota_abort(int){}
#include "../main/storage.hpp"

bool apply(const char* path){
 FILE *f=fopen(path,"rb"); assert(f);
 bool ok=Install(f,fs::file_size(path)); fclose(f); return ok;
}
int main(int argc,char**argv){
 assert(argc==4);
 const char *m=argv[1], *j=argv[2];
 assert(!Boot() && !Install(nullptr,0));
 count=2;assert(!apply(m));count=1;
 factory.size-=65536;assert(!apply(m));factory.size+=65536;
 ota.address+=4096;assert(!apply(m));ota.address-=4096;
 slot.size-=65536;assert(!apply(m));slot.size+=65536;
 assert(!apply(argv[3])); // Recovery cannot install itself
 flash[slot.address+slot.size-1]=0;
 assert(!apply(m)); // unrecognised data even at the last byte
 flash[slot.address+slot.size-1]=255;
 journal.address+=4096;assert(!apply(m));journal.address-=4096;
 tear=true; assert(!apply(m)); tear=false;
 assert(!apply(m)); // torn journal must not authorize recovery
 esp_partition_erase_range(&journal,0,4096); // test fixture reset
 assert(!erases);
 assert(apply(m) && !boots && Boot());
 assert(apply(m) && erases==1);
 fs::copy_file(j,"bad.bin");
 fs::resize_file("bad.bin",512);
 assert(!apply("bad.bin"));
 fs::copy_file(j,"bad.bin",fs::copy_options::overwrite_existing);
 {std::fstream f("bad.bin",std::ios::binary|std::ios::out|std::ios::in);
  f.seekp(0); f.put(0);}
 assert(!apply("bad.bin") && erases==1);
 // Alter the payload and append a fresh SHA. Still outside the catalogue.
 std::vector<uint8_t> v(fs::file_size(j));
 std::ifstream(j,std::ios::binary).read((char*)v.data(),v.size());
 v[401]^=1; v[402]^=1;
 mbedtls_sha256(v.data(),v.size()-32,v.data()+v.size()-32,0);
 std::ofstream("bad.bin",std::ios::binary).write((char*)v.data(),v.size());
 assert(!apply("bad.bin") && erases==1);
 std::string tmp=std::string("save-")+catalog[0].hex+".bin.tmp";
 std::ofstream(tmp)<<"keep";
 assert(!apply(j) && erases==1 && fs::file_size(tmp)==4);
 fs::remove(tmp);
 cut=4096;
 assert(!apply(j) && !Boot() && erases==2);
 cut=SIZE_MAX;
 assert(!apply(j) && erases==2);
 std::string backup;
 for(auto &e:fs::directory_iterator(".")){
   if(e.path().filename().string().find("save-")==0)backup=e.path().string();
 }
 assert(!backup.empty() && apply(backup.c_str()) && Boot());
 fs::resize_file(backup,128);
 assert(!apply(j) && erases==3 && Boot());
 fs::remove(backup);
 corrupt=true; assert(!apply(j) && !Boot());corrupt=false;
 assert(apply(m));
 for(size_t failAt:{size_t(0),size_t(405504),size_t(806912)}){
   cut=failAt; assert(!apply(j) && !Boot());
   cut=SIZE_MAX; assert(apply(backup.c_str()) && Boot());
 }
 int start=erases;
 for(int i=0;i<100;i++){
   assert(apply(i%2?m:j));assert(Boot());
 }
 assert(erases==start+100);
 for(size_t i=0;i<flash.size();++i)
   if(i<slot.address || i>=slot.address+slot.size)assert(flash[i]==255);
 printf("PASS: 100 replacements, %d mock erases, %d boot selections\n",erases,boots);
 puts("PASS: unknown data, torn marker, journal bounds, wrong restore, existing temporary backup");
 puts("PASS: layout guards, empty slot, identical install, wrong app, truncated, modified and rehashed files");
 puts("PASS: interrupted OTA, restore, corrupt backup, flash corruption, write boundaries");
}
