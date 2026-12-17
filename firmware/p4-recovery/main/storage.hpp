// SPDX-License-Identifier: GPL-3.0
// Compiled by both the ESP-IDF project and the host fault-injection tests.
#pragma once
const esp_partition_t *Active() {
  const auto *running = esp_ota_get_running_partition();
  const auto *app = esp_partition_find_first(ESP_PARTITION_TYPE_APP,
      ESP_PARTITION_SUBTYPE_APP_OTA_0, nullptr);
  const auto *ota = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
      ESP_PARTITION_SUBTYPE_DATA_OTA, nullptr);
  if (!running || running->subtype != ESP_PARTITION_SUBTYPE_APP_FACTORY ||
      running->address != 0x20000 || running->size != 0x180000 ||
      !app || app->address != 0x1a0000 || app->size != 0xd80000 ||
      !ota || ota->address != 0xf000 || ota->size != 0x2000 ||
      esp_ota_get_app_partition_count() != 1) return nullptr;
  return app;
}

// Only the two reference build identities are candidates. Compare the digest
// embedded by esptool (not the hash of the complete file) before any erase.
bool Allowed(const uint8_t *digest, size_t size) {
  static const struct { size_t bytes; const char *hex; } catalog[] = {
    {7965664, "d337fda6010fdb75833f948f4ed27d4e6051d2b09cda1e3ae463587e1a3c310f"},
    {810992, "86dbce3edea14ee94aee768ffdba03746e5c04d670775f2995b7cf81180b5f94"},
  };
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

bool Inspect(const esp_partition_t *part, esp_image_metadata_t &meta, uint8_t digest[32]) {
  if (!part) return false;
  esp_partition_pos_t pos{part->address, part->size};
  return esp_image_verify(ESP_IMAGE_VERIFY, &pos, &meta) == ESP_OK &&
         meta.image.hash_appended && meta.image_len >= 32 && meta.image_len <= part->size &&
         esp_partition_read(part,meta.image_len-32,digest,32) == ESP_OK &&
         Allowed(digest,meta.image_len);
}

bool Boot() {
  const auto *part = Active();
  esp_image_metadata_t meta{};
  uint8_t digest[32];
  return Inspect(part,meta,digest) && esp_ota_set_boot_partition(part) == ESP_OK;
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

// refuse to discard any valid unrecognised app, or to proceed on read errors
bool Backup(const esp_partition_t *part, const uint8_t expected[32], bool &same) {
  esp_partition_pos_t pos{part->address,part->size};
  esp_image_metadata_t meta{};
  auto result = esp_image_verify(ESP_IMAGE_VERIFY,&pos,&meta);
  if (result == ESP_ERR_IMAGE_INVALID) return true; // empty or interrupted
  uint8_t digest[32];
  if (result != ESP_OK || !Inspect(part,meta,digest)) return false;
  same = !memcmp(expected,digest,32);
  if (same) return true;
  std::string path = std::string(kFirmwareDir) + "/save-";
  for (uint8_t v : digest) {
    char hex[3];
    snprintf(hex,sizeof(hex),"%02x",v);
    path += hex;
  }
  path += ".bin";
  const std::string tmp = path + ".tmp";
  auto verified=[&](){
    FILE *old=fopen(path.c_str(),"rb");
    if(!old) return false;
    uint8_t stored[32];
    bool good=CompatibleApp(old,meta.image_len) &&
       !fseek(old,meta.image_len-32,SEEK_SET) && fread(stored,1,32,old)==32 &&
       fgetc(old)==EOF && !memcmp(stored,digest,32);
    fclose(old);
    return good;
  };
  struct stat st{};
  if (stat(path.c_str(),&st)==0) return verified();
  SetProgress("Sauvegarde SD...",0);
  FILE *out=fopen(tmp.c_str(),"wb");
  if(!out) return false;
  uint8_t block[2048];
  bool ok=true;
  for(size_t offset=0;ok && offset<meta.image_len;){
    size_t take=std::min(sizeof(block),size_t(meta.image_len-offset));
    ok=esp_partition_read(part,offset,block,take)==ESP_OK && fwrite(block,1,take,out)==take;
    offset+=take;
  }
  if(fclose(out)!=0 || !ok) return false;
  if(rename(tmp.c_str(),path.c_str())!=0) return false;
  return verified();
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
    SetProgress("Sauvegarde impossible - application intacte",-1);
    return false;
  }
  if (same) { SetProgress("Deja installe",100); return true; }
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
  SetProgress("Image verifiee. Demarrage manuel.",100);
  return true;
}
