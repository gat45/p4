"""Build companion slot 0 from the sibling TFT tree. Always stage separately."""
import re, shutil,sys
from pathlib import Path
src=Path(__file__).resolve().parent
tree=src.parent/"meck-orbe-tft"
out=Path(sys.argv[1]).resolve()
if out.exists():raise SystemExit("Use a fresh destination")
shutil.copytree(tree,out,ignore=shutil.ignore_patterns("managed_components","build","dist",".git","sdkconfig","dependencies.lock"))
def patch(file,a,b):
 p=out/file
 s=p.read_text()
 if a not in s:raise SystemExit("missing source anchor "+a)
 p.write_text(s.replace(a,b))
manifest=out/"main/idf_component.yml"
s=manifest.read_text()
manifest.write_text(s[:s.index("  espressif/esp_hosted:")]+"""  espressif/esp_hosted:
    version: "2.12.12"
  espressif/esp_wifi_remote:
    version: "~1.4.2"

"""+s[s.index("  espressif/esp_lcd_usb_display:"):])
shutil.copy(src/"dual-tft.csv",out/"partitions.csv")
cfg=(out/"tools/ci/sdkconfig.base").read_text()
for line in (out/"tools/ci/variants/tft-nokeyboard-ble.conf").read_text().splitlines()+['CONFIG_ESP_HOST_WIFI_ENABLED=y','CONFIG_SPIRAM_MALLOC_ALWAYSINTERNAL=1024','CONFIG_ESP_HOSTED_MEMPOOL_PREFER_SPIRAM=y','CONFIG_ESP_HOSTED_DFLT_TASK_FROM_SPIRAM=y']:
 m=re.match(r'(?:# )?(CONFIG_\w+)',line)
 if m:
  cfg=re.sub(r'(?m)^(?:# )?'+m[1]+r'(?:=| ).*$', '',cfg)
  cfg+='\n'+line+'\n'
(out/"sdkconfig").write_text(cfg)
