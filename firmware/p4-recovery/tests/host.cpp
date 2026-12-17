#include "flash_mock.hpp"
std::string status;
void SetProgress(const char*s,int){status=s;}
constexpr char kFirmwareDir[]=".";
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
 uint8_t stale[32]={1};
 assert(ArmRestore(stale));
 assert(apply(m) && erases==1);
 for(size_t i=0;i<journal.size;i++) assert(flash[journal.address+i]==255);
 tear=true; assert(!Boot()); tear=false;
 ticket.address+=4096;assert(!Boot());ticket.address-=4096;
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
 std::string digest;
 for(size_t i=0;i<32;i++){
   char hex[3];
   snprintf(hex,sizeof(hex),"%02x",flash[slot.address+fs::file_size(m)-32+i]);
   digest+=hex;
 }
 std::string tmp=std::string("save-")+digest+".bin.tmp";
 std::ofstream(tmp)<<"keep";
 assert(!apply(j) && erases==1 && fs::file_size(tmp)==4);
 fs::remove(tmp);
 // Reject even a late mismatch without altering the file or flash.
 const auto pristine=flash;
 assert(ResumePartial()==ResumeResult::None);
 std::vector<char> prefix(65536+93);
 std::ifstream(m,std::ios::binary).read(prefix.data(),prefix.size());
 prefix.back()^=1;
 std::ofstream(tmp,std::ios::binary).write(prefix.data(),prefix.size());
 assert(ResumePartial()==ResumeResult::Blocked && flash==pristine);
 assert(fs::file_size(tmp)==prefix.size());
 prefix.back()^=1;
 std::ofstream(tmp,std::ios::binary).write(prefix.data(),prefix.size());
 assert(ResumePartial()==ResumeResult::Saved && flash==pristine);
 assert(!fs::exists(tmp) && ResumePartial()==ResumeResult::None);
 auto saved=tmp.substr(0,tmp.size()-4);
 assert(fs::file_size(saved)==fs::file_size(m));
 fs::rename(saved,tmp); // power loss after closing the temporary backup
 cut=4096;
 assert(!apply(j) && !Boot() && erases==2);
 cut=SIZE_MAX;
 assert(!fs::exists(tmp));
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
   if((i<slot.address || i>=slot.address+slot.size) && (i<ticket.address || i>=ticket.address+44))assert(flash[i]==255);
 printf("PASS: 100 replacements, %d mock erases, %d boot selections\n",erases,boots);
 puts("PASS: unknown data, torn marker, journal bounds, wrong restore, existing temporary backup");
 puts("PASS: layout guards, empty slot, identical install, wrong app, truncated, modified and rehashed files");
 puts("PASS: interrupted OTA, restore, corrupt backup, flash corruption, write boundaries");
}
