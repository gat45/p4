# Carte SD et experts ORBE : parallèle, RAID et STT/TTS (18 décembre 2026)

Question : avec une carte SD, peut-on mettre les experts MoE en parallèle
ou en RAID, et y loger STT/TTS (151,1 Mo et 145,2 Mo) pour gagner ?

Périmètre : la LilyGO T-Display P4 rev 1.0 du projet et l'émulateur (rev 1.0).
La conclusion vaut aussi pour une carte P4X (rev 3) : le contrôleur SDMMC et
ses 2 slots qui basculent sont les mêmes dans le silicium. Ce qui change entre
les cartes, c'est la révision du CPU et l'écran, pas le RAID SD.

## Verdict court

- **RAID impossible sur la carte actuelle** : un seul emplacement microSD.
  Le P4 a 2 slots SDMMC dans le silicium, mais un **seul contrôleur** qui
  bascule de slot avant chaque commande. Deux cartes câblées ne donnent donc
  pas deux débits simultanés.
- **Experts ORBE actuels : aucun gain par la SD.** Un expert = 1 600
  paramètres = 1,6 Ko en Q8 (0,8 Ko en Q4). Le modèle Fusion complet fait
  ~422 Ko en Q8. Tout tient dans les 32 Mo de PSRAM ; la SD ne fait
  qu'ajouter de la latence.
- **STT/TTS : SD utile comme stockage, pas pour l'exécution interactive.**
  Lire 151 Mo ou 145 Mo sur une carte 4 bits / 20 MHz prend ~15 s au mieux
  (débit brut 10 Mo/s), trop lent pour une réponse vocale immédiate.

## 1. Ce que permet réellement le matériel

| Élément | Fait | Source |
|---|---|---|
| Slots SDMMC P4 | 2 | `soc_caps.h` : `SOC_SDMMC_NUM_SLOTS 2` |
| Contrôleur | 1 seul, changement de slot | `sdmmc_host.c` : `sdmmc_host_change_to_slot(slot)` avant commande |
| Carte LilyGO | 1 seul socket microSD | logs Meck R2.2 : `EMUSD, SDHC, 4 bits, 20 MHz` |
| Débit brut 4 bits 20 MHz | 10 Mo/s maximum | `HARDWARE_OPTIMIZATION.md` |
| DMA SDMMC vers PSRAM | oui | `SOC_SDMMC_PSRAM_DMA_CAPABLE 1` |
| UHS-I | oui dans le P4 | dépend du câblage et de la carte, non testé ici |

Conséquence : même avec deux cartes, les lectures sont **entrelacées** sur
le même bus, pas exécutées en parallèle. Un RAID 0 sur deux cartes ne
doublerait pas le débit. Un RAID 1 ne l'améliore pas du tout.

## 2. Taille des experts ORBE actuels

Calcul sur `orbe_fusion.py` (d=128, L=4, E=4, F=64, r=8) :

| Grandeur | Valeur |
|---|---:|
| Un expert (delta_a + delta_b + bias) | 1 600 paramètres |
| Un expert Q8 / Q4 | 1,6 Ko / 0,8 Ko |
| 16 experts (4 couches x 4) Q8 / Q4 | 25,6 Ko / 12,8 Ko |
| Modèle complet V=257 Q8 / Q4 | ~422 Ko / ~211 Ko |
| Modèle complet V=1024 Q8 / Q4 | ~614 Ko / ~307 Ko |
| PSRAM libre observée dans ESP-EMU | 33 264 992 octets avant réserve |

Les poids tiennent largement en PSRAM. Mettre un expert sur SD ne réduit ni
la RAM utile ni le temps de calcul : cela ajoute au moins une lecture de
carte par couche et par token.

## 3. Quand la SD peut servir aux experts

Seulement pour un modèle **plus gros que la PSRAM**, par exemple PFor-180M
(44 Mo sur SD dans `MOE_PLAN.md`). Dans ce cas :

1. **Experts chauds en PSRAM.** Le relevé MoE existant donne 31,74 % de
   hits avec 1 expert en cache et 99,99 % avec 4 experts (`BLIND_SPOTS.md`
   n° 22). Quatre experts chauds suffisent donc presque toujours.
2. **Experts froids sur SD**, chargés à la demande.
3. **Préchargement DMA** pendant le calcul du token courant, avec double
   buffer PSRAM. Le bus reste unique, mais le temps de lecture peut être
   masqué.
4. **Coût d'un défaut de cache** : ~1,5 Mo par expert pour 44 Mo / 29.
   À 10 Mo/s : ~150 ms ; à 20 Mo/s : ~75 ms. Le gain n'existe que si le
   taux de hits est très élevé.

Le « parallèle » utile ici est donc **calcul + lecture DMA simultanés**,
pas deux cartes en RAID.

## 4. STT/TTS sur SD

Poids mesurés sur hôte : Whisper tiny 151,1 Mo ; MMS-TTS-fra 145,2 Mo.

| Débit SD | Whisper tiny | MMS-TTS-fra |
|---:|---:|---:|
| 2,5 Mo/s (1 bit 20 MHz) | 60,4 s | 58,1 s |
| 10 Mo/s (4 bits 20 MHz) | 15,1 s | 14,5 s |
| 20 Mo/s (4 bits 40 MHz) | 7,6 s | 7,3 s |
| 50 Mo/s (UHS-I SDR50) | 3,0 s | 2,9 s |

Le mode Meck observé était 4 bits à 20 MHz : **~15 s pour lire un modèle
entier**, sans compter le calcul P4. De plus, 151 + 145 Mo ne tiennent pas
en PSRAM simultanément. Un flux couche par couche réduirait la mémoire mais
pas ce délai.

Options réalistes :
- garder STT/TTS sur l'hôte ou le téléphone (déjà fait dans
  `lang-fr/voice/`), le P4 gardant le LLM et les outils ;
- pour une exécution embarquée, viser des modèles distillés/quantifiés de
  quelques Mo à ~16 Mo qui tiennent en PSRAM, pas dans la SD ;
- utiliser la SD pour stocker et échanger les modèles, pas pour les lire à
  chaque token ou chaque phrase.

## Limites

Aucune mesure sur carte SD physique ni sur P4 réel. Les débits sont les
valeurs brutes du projet ; les tests HW04, HW06 et HW14 restent à faire sur
carte. ESP-EMU 1.6.0 accepte une image SD (slot 0 ou 1) mais ne mesure pas
les performances électriques ou temps réel du support.
