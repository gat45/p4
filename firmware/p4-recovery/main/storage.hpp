// SPDX-License-Identifier: GPL-3.0
// Compiled by both the ESP-IDF project and the host fault-injection tests.
#pragma once
#include <cerrno>
#include "../bootloader_components/r2/ticket.h"
const esp_partition_t *LaunchSector() {
#ifdef P4_LIVE_TABLE
  static esp_partition_t raw{};
  static bool ready=false;
  const auto *anchor=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
      ESP_PARTITION_SUBTYPE_DATA_NVS,"nvs");
  if (!anchor) return nullptr;
  if (!ready) {
    raw=*anchor; raw.address=R2_SECTOR; raw.size=4096;
    raw.erase_size=4096; raw.subtype=static_cast<esp_partition_subtype_t>(0x41);
    strncpy(raw.label,"launch",sizeof(raw.label)-1); ready=true;
  }
  return &raw;
#else
  const auto *p=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,static_cast<esp_partition_subtype_t>(0x41),"launch");
  return p && p->address==R2_SECTOR && p->size==4096 ? p : nullptr;
#endif
}
// One scratch sector in the original unused gap. This is a recovery
// constraint on the next write, NEVER a permission to start an app.
const esp_partition_t *Journal() {
#ifdef P4_LIVE_TABLE
  static esp_partition_t raw{};
  static bool ready=false;
  const auto *anchor=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
      ESP_PARTITION_SUBTYPE_DATA_NVS,"nvs");
  if (!anchor) return nullptr;
  if (!ready) {
    raw=*anchor; raw.address=0x12000; raw.size=4096;
    raw.erase_size=4096; raw.subtype=static_cast<esp_partition_subtype_t>(0x40);
    strncpy(raw.label,"transaction",sizeof(raw.label)-1); ready=true;
  }
  return &raw;
#else
  auto *p=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,static_cast<esp_partition_subtype_t>(0x40),"transaction");
  return p && p->address==0x12000 && p->size==4096 ? p : nullptr;
#endif
}

const esp_partition_t *Active() {
  const auto *running = esp_ota_get_running_partition();
  const auto *app = esp_partition_find_first(ESP_PARTITION_TYPE_APP,
#ifdef P4_LIVE_TABLE
      ESP_PARTITION_SUBTYPE_APP_OTA_1, "meshtastic");
#else
      ESP_PARTITION_SUBTYPE_APP_OTA_0, nullptr);
#endif
  const auto *ota = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
      ESP_PARTITION_SUBTYPE_DATA_OTA, nullptr);
  if (!LaunchSector() || !Journal() || !running || running->subtype != ESP_PARTITION_SUBTYPE_APP_FACTORY ||
#ifdef P4_LIVE_TABLE
      running->address != 0x20000 || running->size != 0xe0000 ||
      !app || app->address != 0x780000 || app->size != 0x7e0000 ||
#else
      running->address != 0x20000 || running->size != 0x180000 ||
      !app || app->address != 0x1a0000 || app->size != 0xd80000 ||
#endif
      !ota || ota->address != 0xf000 || ota->size != 0x2000 ||
      esp_ota_get_app_partition_count() !=
#ifdef P4_LIVE_TABLE
      2
#else
      1
#endif
      ) {
#ifdef P4_LIVE_TEST
    printf("TEST Active reject run=%p/%x/%lx launch=%p journal=%p app=%p/%x/%lx ota=%p/%x/%lx count=%u\n",
           (void*)running, running ? (unsigned)running->address : 0u,
           running ? (unsigned long)running->size : 0ul,
           (void*)LaunchSector(), (void*)Journal(), (void*)app,
           app ? (unsigned)app->address : 0u, app ? (unsigned long)app->size : 0ul,
           (void*)ota, ota ? (unsigned)ota->address : 0u,
           ota ? (unsigned long)ota->size : 0ul,
           (unsigned)esp_ota_get_app_partition_count());
#endif
    return nullptr;
  }
  return app;
}

// Only the reference build identities are candidates. Compare the digest
// embedded by esptool (not the hash of the complete file) before any erase.
  static const struct { size_t bytes; const char *hex; } catalog[] = {
#if defined(P4_LIVE_TABLE) || defined(P4_PREVIEW_LIVE)
    {7837360, "781423836fe603dd8ee6342b2fd81109838da02e5726becbd3bf9ad22313980a"}, // R2.14 SDIO readiness and same-rate re-probe
    {7836624, "e9f3a8cc446283a7320afe1cbd127935b78daa8996a3b9725ccedc77b5f0cad8"}, // R2.13 asynchronous WiFi
    {7836752, "1181607094516c0400ba9e09dbb3d3407e77b81d0a8a56c85c507df08e71f0c7"}, // R2.12 SDIO and gauge
    {7840240, "4f601740fd21a0235da2773d75eb16d965ff7c58efbbe990deec5625d6b2f175"}, // R2.11 SDIO probe
    {7840096, "4587d160691f56ad7c27d5e85d532e84b6aefbedb862682420dd28bc57f07ba0"}, // R2.10 PSRAM
    {7839920, "9346cbe5002f0cc43a86b5316e3e256ce7e920255123fc4c9054649e9196a3c9"}, // R2.9 TFT ESP-AT only
    {7965984, "c39d291bdae6858414fe75e0da67f9e541034d209d9731a5024a448641264a7f"}, // Meck 0.9.2 TFT ESP-AT, mesh_nvs 0xf60000
    {2853568, "7dd860568b92a68cf93714113dbcfe5ef76602ea5b52e9b6246c48bf3cc9d0ca"}, // Orbe voice P4 (TTS/I2S/minGRU/Engram) dist 2026-12-18
#else
    {7965984, "3dbead56a8c9e48b2fee6272823eca6cca05070a45ac254f052c228175790b9f"}, // Meck TFT WDT, isolated mesh_nvs
#endif
    {7965728, "eeb792ac151d46bd9405772c6c5d835758b5a4cd1394e7d6ab7bd58f02febc8b"}, // Meck TFT WDT, early P4 DFS guard
    {7965552, "a27b38c769eeb74938825ec63fd6008764c9a19947b65c747a2b752e197e931b"}, // Meck 0.9.2 TFT WiFi + progress watchdog
    {7965664, "d337fda6010fdb75833f948f4ed27d4e6051d2b09cda1e3ae463587e1a3c310f"},
    {810992, "86dbce3edea14ee94aee768ffdba03746e5c04d670775f2995b7cf81180b5f94"},
#ifdef P4_LIVE_TEST
    // Synthetic no-yield guest. This entry exists only in the test build
    // consumed by live_watchdog_check.py and is deliberately absent from
    // every production image.
    {150320, "fd5fb0f2920ac9875a18c4ecde2d1a5452b61ff277802449dcd6131ca025130b"},
#endif
  };
bool Allowed(const uint8_t *digest, size_t size) {
  const char *digits = "0123456789abcdef";
  for (const auto &item : catalog) {
    if (item.bytes != size) continue;
    size_t i = 0;
    for (; i < 32; ++i) {
      if (item.hex[2*i] != digits[digest[i] >> 4] ||
          item.hex[2*i+1] != digits[digest[i] & 15]) break;
    }
    if (i == 32) return true;
  }
  return false;
}

bool Readback(const esp_partition_t *part,size_t n,const uint8_t expected[32]) {
  uint8_t block[2048], hash[32];
  mbedtls_sha256_context ctx;
  mbedtls_sha256_init(&ctx);
  bool ok=!mbedtls_sha256_starts(&ctx,0);
  for (size_t i=0;ok && i<n;) {
    size_t take=std::min(n-i,sizeof(block));
    ok=esp_partition_read(part,i,block,take)==ESP_OK &&
       !mbedtls_sha256_update(&ctx,block,take);
    i+=take;
  }
  ok=ok && !mbedtls_sha256_finish(&ctx,hash) && !memcmp(hash,expected,32);
  mbedtls_sha256_free(&ctx);
  return ok;
}

bool Inspect(const esp_partition_t *part, esp_image_metadata_t &meta, uint8_t digest[32]) {
  if (!part) return false;
  esp_partition_pos_t pos{part->address, part->size};
#ifdef ESP_PLATFORM
  const auto started=esp_timer_get_time();
#endif
  const esp_err_t verify = esp_image_verify(ESP_IMAGE_VERIFY, &pos, &meta);
  if (verify!=ESP_OK || !meta.image.hash_appended || meta.image_len<32 ||
      meta.image_len>part->size ||
      esp_partition_read(part,meta.image_len-32,digest,32)!=ESP_OK ||
      !Allowed(digest,meta.image_len)) {
#ifdef P4_LIVE_TEST
    printf("TEST Inspect reject verify=%d len=%lu hash=%d digest=%02x%02x%02x%02x\n",
           (int)verify,(unsigned long)meta.image_len,meta.image.hash_appended,
           digest[0],digest[1],digest[2],digest[3]);
#endif
    return false;
  }
#ifdef ESP_PLATFORM
  const auto validated=esp_timer_get_time();
#endif
  const bool ok=Readback(part,meta.image_len-32,digest);
#ifdef ESP_PLATFORM
  printf("Inspect bytes=%lu idf_catalog_us=%lld readback_sha_us=%lld\n",
         (unsigned long)meta.image_len,(long long)(validated-started),
         (long long)(esp_timer_get_time()-validated));
#endif
  return ok;
}

bool Boot() {
  const auto *part = Active();
  esp_image_metadata_t meta{};
  uint8_t digest[32];
  const auto *sector=LaunchSector();
  if (!sector || !Inspect(part,meta,digest)) return false;
  r2_ticket_t t{}, readback{};
  t.size=meta.image_len;
  memcpy(t.digest,digest,sizeof(t.digest));
  t.crc=esp_rom_crc32_le(0,reinterpret_cast<const uint8_t*>(&t),offsetof(r2_ticket_t,crc));
  t.commit=R2_ARMED;
  // OTA provides the guest its normal pending/valid state. The independent
  // launch record is committed last, only after the payload is read back.
  constexpr size_t body=offsetof(r2_ticket_t,commit);
  const esp_err_t erased=esp_partition_erase_range(sector,0,sector->size);
  const esp_err_t written=erased==ESP_OK ? esp_partition_write(sector,0,&t,body) : erased;
  const esp_err_t read=written==ESP_OK ? esp_partition_read(sector,0,&readback,sizeof(readback)) : written;
  const bool header_ok=read==ESP_OK && !memcmp(&t,&readback,body) && readback.commit==UINT32_MAX;
  const esp_err_t ota_set=header_ok ? esp_ota_set_boot_partition(part) : ESP_FAIL;
#ifdef P4_LIVE_TEST
  printf("TEST Boot stage erase=%d write=%d read=%d header=%d ota=%d\n",
         (int)erased,(int)written,(int)read,int(header_ok),(int)ota_set);
#endif
  if (ota_set!=ESP_OK) return false;
  if (esp_partition_write(sector,body,&t.commit,sizeof(t.commit))==ESP_OK &&
      esp_partition_read(sector,0,&readback,sizeof(readback))==ESP_OK &&
      !memcmp(&t,&readback,sizeof(t))) return true;
  uint32_t zero=0;
  esp_partition_write(sector,body,&zero,sizeof(zero));
  return false;
}

bool CompatibleApp(FILE *f, size_t size) {
  esp_image_header_t header{};
  esp_image_segment_header_t first{};
  esp_app_desc_t desc{};

  if (size < sizeof(header)+sizeof(first)+sizeof(desc)+32 ||
      fread(&header, sizeof(header), 1, f)!=1 ||
      fread(&first, sizeof(first), 1, f)!=1 ||
      fread(&desc, sizeof(desc), 1, f)!=1 ||
      header.magic!=ESP_IMAGE_HEADER_MAGIC || !header.hash_appended ||
      header.chip_id!=ESP_CHIP_ID_ESP32P4 || header.min_chip_rev_full>100 ||
      (header.max_chip_rev_full && header.max_chip_rev_full<100) ||
      !header.segment_count || first.data_len<sizeof(desc) ||
      desc.magic_word!=ESP_APP_DESC_MAGIC_WORD ||

      fseek(f,0,SEEK_SET)) return false;
  mbedtls_sha256_context ctx;
  mbedtls_sha256_init(&ctx);
  bool ok = mbedtls_sha256_starts(&ctx,0)==0;
  uint8_t buf[2048], expected[32], actual[32];
  for (size_t left=size-32; ok && left; ) {
    size_t take = left<sizeof(buf) ? left : sizeof(buf);
    ok = fread(buf,1,take,f)==take && mbedtls_sha256_update(&ctx,buf,take)==0;
    left-=take;
  }
  ok = ok && fread(expected,1,32,f)==32 && mbedtls_sha256_finish(&ctx,actual)==0 &&
       !memcmp(actual,expected,32) && Allowed(actual,size) && fgetc(f)==EOF && !ferror(f) && fseek(f,0,SEEK_SET)==0;
  mbedtls_sha256_free(&ctx);
  return ok;
}

struct Record {
  uint32_t version;
  uint8_t restore[32];
  uint8_t hash[32];
};

bool RecordValid(const Record &r) {
  uint8_t hash[32];
  return r.version==0x52430101 &&
         !mbedtls_sha256(reinterpret_cast<const uint8_t *>(&r),36,hash,0) &&
         !memcmp(hash,r.hash,32);
}

bool ArmRestore(const uint8_t digest[32]) {
  const auto *p=Journal();
  Record r{}, copy{};
  r.version=0x52430101;
  memcpy(r.restore,digest,32);
  return p && !mbedtls_sha256(reinterpret_cast<const uint8_t *>(&r),36,r.hash,0) &&
         esp_partition_erase_range(p,0,p->size)==ESP_OK &&
         esp_partition_write(p,0,&r,sizeof(r))==ESP_OK &&
         esp_partition_read(p,0,&copy,sizeof(copy))==ESP_OK &&
         RecordValid(copy) && !memcmp(&r,&copy,sizeof(r));
}

// An invalid application alone never authorizes erase. A torn marker
// blocks recovery in this prototype, requiring offline inspection.
bool EmptyOrRestore(const esp_partition_t *part,const uint8_t expected[32]) {
  Record r{};
  const auto *p=Journal();
  if (!p || esp_partition_read(p,0,&r,sizeof(r))!=ESP_OK) return false;
  if (RecordValid(r)) return !memcmp(r.restore,expected,32);
  auto erased=[](const uint8_t *b,size_t n) {
    return std::all_of(b,b+n,[](uint8_t v){return v==0xff;});
  };
  if (!erased(reinterpret_cast<const uint8_t *>(&r),sizeof(r))) return false;
  uint8_t buf[2048];
  for (size_t i=0;i<part->size;i+=sizeof(buf)) {
    if (esp_partition_read(part,i,buf,sizeof(buf))!=ESP_OK ||
        !erased(buf,sizeof(buf))) return false;
  }
  return ArmRestore(expected);
}

std::string SavePath(const uint8_t digest[32]) {
  std::string path = std::string(kFirmwareDir) + "/save-";
  for (int i=0;i<32;i++) {
    uint8_t v=digest[i];
    char hex[3];
    snprintf(hex,sizeof(hex),"%02x",v);
    path += hex;
  }
  path += ".bin";
  return path;
}

bool SaveImage(const esp_partition_t *part,const esp_image_metadata_t &meta,
               const uint8_t digest[32],bool onlyPending) {
  const std::string path=SavePath(digest);
  const std::string tmp = path + ".tmp";
  auto verified=[&](const std::string &candidate){
    FILE *old=fopen(candidate.c_str(),"rb");
    if(!old) return false;
    uint8_t stored[32];
    bool good=CompatibleApp(old,meta.image_len) &&
       !fseek(old,meta.image_len-32,SEEK_SET) && fread(stored,1,32,old)==32 &&
       fgetc(old)==EOF && !memcmp(stored,digest,32);
    fclose(old);
    return good;
  };
  struct stat st{};
  if (stat(path.c_str(),&st)==0) return verified(path);
  if (errno!=ENOENT) return false;
  size_t offset=0;
  uint8_t block[2048];
  FILE *out=nullptr;
  if (stat(tmp.c_str(),&st)==0) {
    // Do not truncate, trust file length alone or resume a foreign image.
    if (st.st_size<=0 || size_t(st.st_size)>meta.image_len) return false;
    out=fopen(tmp.c_str(),"r+b");
    if (!out) return false;
    uint8_t saved[sizeof(block)];
    SetProgress("Verification de la sauvegarde...",0);
    while(offset<size_t(st.st_size)) {
      size_t take=std::min(sizeof(block),size_t(st.st_size)-offset);
      if (esp_partition_read(part,offset,block,take)!=ESP_OK ||
          fread(saved,1,take,out)!=take || memcmp(block,saved,take)) {
        fclose(out);
        return false;
      }
      offset+=take;
    }
    if (fgetc(out)!=EOF || ferror(out) || fseek(out,offset,SEEK_SET)!=0) {
      fclose(out);
      return false;
    }
    printf("Backup resume offset=%lu\n",(unsigned long)offset);
  } else {
    if (errno!=ENOENT || onlyPending) return false;
    out=fopen(tmp.c_str(),"wb");
    if (!out) return false;
  }
  SetProgress(offset ? "Reprise sauvegarde SD..." : "Sauvegarde SD...",int(offset*100/meta.image_len));
  bool ok=true;
  for(;ok && offset<meta.image_len;){
    size_t take=std::min(sizeof(block),size_t(meta.image_len-offset));
    take=std::min(take,65536-offset%65536);
    ok=esp_partition_read(part,offset,block,take)==ESP_OK && fwrite(block,1,take,out)==take;
    offset+=take;
    // Bound the dirty tail of large FAT backups. A partial temporary file
    // remains untrusted even after a successful checkpoint.
    if (ok && offset<meta.image_len && offset%65536==0) {
      ok=fflush(out)==0;
#ifdef ESP_PLATFORM
      if (ok) ok=fsync(fileno(out))==0;
#endif
      if(ok && offset%262144==0) SetProgress("Sauvegarde SD...", int(offset*100/meta.image_len));
    }
  }
  if (ok) ok=fflush(out)==0;
#ifdef ESP_PLATFORM
  if (ok) ok=fsync(fileno(out))==0;
#endif
  if(fclose(out)!=0 || !ok) return false;
  if(rename(tmp.c_str(),path.c_str())!=0) return false;
  return verified(path);
}

// Mount-time recovery never touches OTA selection, journal or slot.
enum class ResumeResult { None, Saved, Blocked };
ResumeResult ResumePartial() {
  const auto *part=Active();
  esp_image_metadata_t meta{};
  uint8_t digest[32];
  if (!Inspect(part,meta,digest)) return ResumeResult::None;
  std::string path=SavePath(digest);
  struct stat st{};
  if (stat((path+".tmp").c_str(),&st)!=0)
    return errno==ENOENT ? ResumeResult::None : ResumeResult::Blocked;
  if (stat(path.c_str(),&st)==0 || errno!=ENOENT) return ResumeResult::Blocked;
  return SaveImage(part,meta,digest,true) ? ResumeResult::Saved : ResumeResult::Blocked;
}

// refuse to discard any valid unrecognised app, or to proceed on read errors
bool Backup(const esp_partition_t *part, const uint8_t expected[32], bool &same) {
  esp_partition_pos_t pos{part->address,part->size};
  esp_image_metadata_t meta{};
  auto result = esp_image_verify(ESP_IMAGE_VERIFY,&pos,&meta);
  if (result == ESP_ERR_IMAGE_INVALID) return EmptyOrRestore(part,expected);
  uint8_t digest[32];
  if (result != ESP_OK || !Inspect(part,meta,digest)) return false;
  same = !memcmp(expected,digest,32);
  if (same) return true;
  return SaveImage(part,meta,digest,false) && ArmRestore(digest);
}

// Factory stays selected throughout. Never set the boot target on installation.
bool Install(FILE *f, size_t size) {
  auto *part = Active();
  if (!part || !f || size > part->size || !CompatibleApp(f,size)) {
    SetProgress("Fichier refuse ou carte illisible",-1);
    return false;
  }
  uint8_t expected[32];
  bool same = false;
  if (fseek(f,size-32,SEEK_SET) || fread(expected,1,32,f)!=32 ||
      fseek(f,0,SEEK_SET) || !Backup(part,expected,same)) {
    SetProgress("Echec sauvegarde - verifier la restauration",-1);
    return false;
  }
  if (same) {
    // Backup already revalidated the complete, allowlisted image. A reset
    // between the last write and cleanup may have left a live restore record.
    const auto *pending=Journal();
    Record r{};
    if (!pending || esp_partition_read(pending,0,&r,sizeof(r))!=ESP_OK ||
        (RecordValid(r) && esp_partition_erase_range(pending,0,pending->size)!=ESP_OK)) {
      SetProgress("Journal a controler",-1);
      return false;
    }
    SetProgress("Deja installe",100);
    return true;
  }
  esp_ota_handle_t handle;
  SetProgress("Installation...",0);
  if (esp_ota_begin(part,size,&handle) != ESP_OK) {
    SetProgress("Erreur OTA - verifier l'application",-1);
    return false;
  }
  uint8_t buf[4096];
  for (size_t offset=0; offset<size;) {
    size_t n = std::min(sizeof(buf),size-offset);
    if (fread(buf,1,n,f)!=n || esp_ota_write(handle,buf,n)!=ESP_OK) {
      esp_ota_abort(handle);
      SetProgress("Interruption - restaurer depuis la SD",-1);
      return false;
    }
    offset+=n;
    if (offset%65536==0) SetProgress("Installation...",int(offset*100/size));
  }
  uint8_t actual[32];
  esp_image_metadata_t meta{};
  if (esp_ota_end(handle)!=ESP_OK || !Inspect(part,meta,actual) ||
      meta.image_len!=size || memcmp(actual,expected,32)) {
    SetProgress("Verification en echec - restaurer",-1);
    return false;
  }
  const auto *journal=Journal();
  if (!journal || esp_partition_erase_range(journal,0,journal->size)!=ESP_OK) {
    SetProgress("Image verifiee - journal a controler",-1);
    return false;
  }
  SetProgress("Image verifiee. Demarrage manuel.",100);
  return true;
}
