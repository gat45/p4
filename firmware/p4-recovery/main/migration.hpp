// SPDX-License-Identifier: GPL-3.0
// One immutable raw backup. Import only Meck namespaces into the dedicated NVS.
// Invoked exclusively while the Recovery operation lock is held.
#pragma once
namespace migration {
constexpr size_t bytes=0x6000;
constexpr uint32_t magic=0x3147494d, begin=0x4147494d, done=0x4447494d;
struct Header {
  uint32_t id;
  uint8_t digest[32];
  uint32_t crc;
  uint32_t pending, complete, sealed;
};
static_assert(sizeof(Header)==52);
constexpr uint32_t seal=0x5347494d;
using Part=const esp_partition_t*;
#ifdef P4_LIVE_TABLE
Part rawArea(uint32_t offset,uint32_t size,uint8_t subtype,const char *label) {
  static esp_partition_t raw[4]{};
  static unsigned used=0;
  const auto *anchor=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
      ESP_PARTITION_SUBTYPE_DATA_NVS,"nvs");
  if (!anchor || used>=4) return nullptr;
  for(unsigned i=0;i<used;i++) if(raw[i].address==offset) return &raw[i];
  raw[used]=*anchor; raw[used].address=offset; raw[used].size=size;
  raw[used].erase_size=4096; raw[used].subtype=static_cast<esp_partition_subtype_t>(subtype);
  strncpy(raw[used].label,label,sizeof(raw[used].label)-1);
  return &raw[used++];
}
#endif
Part area(const char *label,int sub,uint32_t offset,uint32_t size) {
#ifdef P4_LIVE_TABLE
  if (!strcmp(label,"nvs_backup")) return rawArea(0x14000,size,sub,label);
  if (!strcmp(label,"mig_log")) return rawArea(0x1a000,size,sub,label);
#endif
  Part p=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
                  static_cast<esp_partition_subtype_t>(sub),label);
  return p && p->address==offset && p->size==size && !p->encrypted ? p : nullptr;
}
Part logArea() { return area("mig_log",0x42,0x1a000,4096); }
bool valid(const Header &h) {
  return h.id==magic && h.crc==esp_rom_crc32_le(0,(const uint8_t*)&h,offsetof(Header,crc));
}
bool blocked() {
  Header h{};
  auto log=logArea();
  if (!log || esp_partition_read(log,0,&h,sizeof h)!=ESP_OK) return true;
  if (h.pending==UINT32_MAX && h.complete==UINT32_MAX) return false;
  return !valid(h) || h.sealed!=seal || h.pending!=begin || h.complete!=done;
}
bool mark(Part log,size_t offset,uint32_t value) {
  uint32_t check=0;
  return esp_partition_write(log,offset,&value,sizeof value)==ESP_OK &&
         esp_partition_read(log,offset,&check,sizeof check)==ESP_OK && check==value;
}
bool blank(Part p) {
  uint8_t b[512];
  for(size_t i=0;i<p->size;i+=sizeof b) {
    if(esp_partition_read(p,i,b,sizeof b)!=ESP_OK) return false;
    for(auto v:b) if(v!=255) return false;
  }
  return true;
}
struct Store {
  Part source=area("nvs",2,0x9000,bytes);
  Part copy=area("nvs_backup",2,0x14000,bytes);
  Part log=logArea();
  Part dest=area("mesh_nvs",2,
#ifdef P4_LIVE_TABLE
      0xf60000,
#else
      0xf20000,
#endif
      0x10000);
  Header h{};
  std::unique_ptr<uint8_t[]> raw{new(std::nothrow) uint8_t[bytes]};
  bool matches(Part p) {
    uint8_t buf[1024];
    for(size_t off=0;off<bytes;off+=sizeof buf)
      if(esp_partition_read(p,off,buf,sizeof buf)!=ESP_OK ||
         memcmp(buf,raw.get()+off,sizeof buf)) return false;
    return true;
  }
  bool snapshot() {
    if(!source || !copy || !dest || !log || !raw ||
       esp_partition_read(source,0,raw.get(),bytes)!=ESP_OK ||
       esp_partition_read(log,0,&h,sizeof h)!=ESP_OK) return false;
    Header wanted{};
    memset(&wanted,0xff,sizeof wanted);
    wanted.id=magic;
    if(mbedtls_sha256(raw.get(),bytes,wanted.digest,0)!=0) return false;
    wanted.crc=esp_rom_crc32_le(0,(uint8_t*)&wanted,offsetof(Header,crc));
    constexpr size_t body=offsetof(Header,pending);
    if(!valid(h)) {
      // Only claim an unused gap. Never erase unknown sectors or a previous backup.
      if(!blank(log) ||
         !blank(copy) ||
         esp_partition_write(log,0,&wanted,body)!=ESP_OK ||
         esp_partition_read(log,0,&h,sizeof h)!=ESP_OK || !valid(h)) return false;
    }
    if(memcmp(&wanted,&h,body)) return false;
    if(h.sealed==seal) return matches(source) && matches(copy);
    if((h.sealed & seal)!=seal || h.pending!=UINT32_MAX || h.complete!=UINT32_MAX) return false;
    {
      uint8_t block[1024];
      for(size_t off=0;off<bytes;off+=sizeof block) {
        if(esp_partition_read(copy,off,block,sizeof block)!=ESP_OK) return false;
        if(!memcmp(block,raw.get()+off,sizeof block)) continue;
        // A torn program may leave additional ones. Never clear unrelated data.
        for(size_t i=0;i<sizeof block;i++)
          if((block[i]&raw[off+i])!=raw[off+i]) return false;
        if(esp_partition_write(copy,off,raw.get()+off,sizeof block)!=ESP_OK) return false;
        if(!off) puts("MIG snapshot first block");
      }
    }
    return matches(source) && matches(copy) && mark(log,offsetof(Header,sealed),seal);
  }
};

struct Handle {
  nvs_handle_t id=0;
  ~Handle() { if(id) nvs_close(id); }
};
enum class Phase { Check, Import, Verify };
enum class Result { Ok, Conflict, Error, Empty, Saved, Already };
template<class T>
Result scalar(nvs_handle_t from,nvs_handle_t to,const char *key,Phase phase,
              esp_err_t (*get)(nvs_handle_t,const char*,T*),
              esp_err_t (*set)(nvs_handle_t,const char*,T)) {
  T value{}, existing{};
  if(get(from,key,&value)!=ESP_OK) return Result::Error;
  auto err=to?get(to,key,&existing):ESP_ERR_NVS_NOT_FOUND;
  if(err==ESP_OK) return existing==value ? Result::Ok : Result::Conflict;
  if(err!=ESP_ERR_NVS_NOT_FOUND) return Result::Conflict;
  if(phase==Phase::Check) return Result::Ok;
  if(phase!=Phase::Import || set(to,key,value)!=ESP_OK || nvs_commit(to)!=ESP_OK ||
     get(to,key,&existing)!=ESP_OK || existing!=value) return Result::Error;
  return Result::Ok;
}
Result transfer(nvs_handle_t from,nvs_handle_t to,const nvs_entry_info_t &item,Phase phase) {
  auto key=item.key;
  switch(item.type) {
#define INTEGER(TYPE,fn) case NVS_TYPE_##TYPE: return scalar(from,to,key,phase,nvs_get_##fn,nvs_set_##fn)
    INTEGER(U8,u8); INTEGER(U16,u16); INTEGER(U32,u32); INTEGER(U64,u64);
    INTEGER(I8,i8); INTEGER(I16,i16); INTEGER(I32,i32); INTEGER(I64,i64);
#undef INTEGER
    case NVS_TYPE_STR: case NVS_TYPE_BLOB: break;
    default: return Result::Error;
  }
  bool str=item.type==NVS_TYPE_STR;
  auto get=[&](nvs_handle_t h,char *buf,size_t *n){
    return str?nvs_get_str(h,key,buf,n):nvs_get_blob(h,key,buf,n);
  };
  size_t n=0;
  if(get(from,nullptr,&n)!=ESP_OK || n>bytes) return Result::Error;
  std::unique_ptr<char[]> value(new(std::nothrow) char[n+1]), other(new(std::nothrow) char[n+1]);
  if(!value || !other || get(from,value.get(),&n)!=ESP_OK) return Result::Error;
  size_t m=n;
  auto err=to?get(to,other.get(),&m):ESP_ERR_NVS_NOT_FOUND;
  if(err==ESP_OK) return m==n && !memcmp(value.get(),other.get(),n) ? Result::Ok : Result::Conflict;
  if(err!=ESP_ERR_NVS_NOT_FOUND) return Result::Conflict;
  if(phase==Phase::Check) return Result::Ok;
  if(phase!=Phase::Import) return Result::Error;
  err=str?nvs_set_str(to,key,value.get()):nvs_set_blob(to,key,value.get(),n);
  m=n;
  if(err!=ESP_OK || nvs_commit(to)!=ESP_OK || get(to,other.get(),&m)!=ESP_OK ||
     m!=n || memcmp(value.get(),other.get(),n)) return Result::Error;
  return Result::Ok;
}
Result walk(Phase phase) {
  unsigned count=0;
  for(const char *ns:{"meshcore","meckui"}) {
    Handle from,to;
    auto err=nvs_open_from_partition("nvs_backup",ns,NVS_READONLY,&from.id);
    if(err==ESP_ERR_NVS_NOT_FOUND) continue;
    if(err!=ESP_OK) return Result::Error;
    err=nvs_open_from_partition("mesh_nvs",ns,phase==Phase::Import?NVS_READWRITE:NVS_READONLY,&to.id);
    if(err!=ESP_OK && !(phase==Phase::Check && err==ESP_ERR_NVS_NOT_FOUND)) return Result::Error;
    nvs_iterator_t it=nullptr;
    err=nvs_entry_find("nvs_backup",ns,NVS_TYPE_ANY,&it);
    while(err==ESP_OK) {
      nvs_entry_info_t item{};
      Result r=nvs_entry_info(it,&item)==ESP_OK ? transfer(from.id,to.id,item,phase) : Result::Error;
      if(r!=Result::Ok) { nvs_release_iterator(it); return r; }
      if(++count==1 && phase==Phase::Import) puts("MIG first key verified");
      err=nvs_entry_next(&it);
    }
    nvs_release_iterator(it);
    if(err!=ESP_ERR_NVS_NOT_FOUND) return Result::Error;
  }
  if(phase==Phase::Verify) printf("MIG verified keys=%u\n",count);
  return count ? Result::Ok : Result::Empty;
}
struct Mount {
  const char *label;
  bool active=false;
  bool open(Part part=nullptr) {
    active=(part ? nvs_flash_init_partition_ptr(part) : nvs_flash_init_partition(label))==ESP_OK;
    return active;
  }
  bool close() {
    if(!active) return true;
    if(nvs_flash_deinit_partition(label)!=ESP_OK) return false;
    active=false;
    return true;
  }
  ~Mount(){ close(); }
};
Result run(bool migrate) {
  Store s;
  if(s.source && blank(s.source)) return Result::Empty;
  if(!s.snapshot()) return Result::Error;
  puts("MIG raw backup verified");
  if(!migrate) return Result::Saved;
  if(s.h.complete==done && s.h.pending==begin) return Result::Already;
  // A cut inside either final word can leave bits at 1. Complete compatible
  // writes only after the same validation, never erase or reset the journal.
  if((s.h.complete & done)!=done || (s.h.pending & begin)!=begin ||
     (s.h.complete!=UINT32_MAX && s.h.pending!=begin)) return Result::Error;
  esp_partition_t immutable=*s.copy;
  immutable.readonly=true;
  Mount from{"nvs_backup"},to{"mesh_nvs"};
  if(!from.open(&immutable) || !s.matches(s.copy) || !to.open()) return Result::Error;
  auto r=walk(Phase::Check);
  if(r!=Result::Ok) return r;
  if(s.h.pending!=begin && !mark(s.log,offsetof(Header,pending),begin)) return Result::Error;
  puts("MIG pending");
  if(walk(Phase::Import)!=Result::Ok || !to.close() || !to.open() ||
     walk(Phase::Verify)!=Result::Ok || !to.close() || !from.close() ||
     !s.matches(s.source) || !s.matches(s.copy)) return Result::Error;
  puts("MIG before commit");
  return mark(s.log,offsetof(Header,complete),done) ? Result::Ok : Result::Error;
}
const char *message(Result r) {
  switch(r) {
    case Result::Ok: return "Migration NVS verifiee";
    case Result::Saved: return "Sauvegarde NVS verifiee";
    case Result::Already: return "Migration deja terminee";
    case Result::Empty: return "Aucune cle Meck";
    case Result::Conflict: return "Conflit NVS - import refuse";
    default: return "Erreur NVS - verifier la sauvegarde";
  }
}
} // namespace migration
