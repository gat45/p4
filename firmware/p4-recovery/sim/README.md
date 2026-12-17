# Recovery R1.2 · simulateur Windows

![Capture LVGL en RGB565 après installation simulée](preview.png)

Le programme utilise la même vue `main/ui.hpp` et les mêmes contrôles de stockage `main/storage.hpp` que le firmware TFT. Résolution logique 540 × 1168. Sous Windows, SDL2 fournit la fenêtre et la souris. L'image active et le journal résident en RAM et disparaissent à la fermeture. La microSD est un dossier **réel** de travail. Utiliser uniquement des copies de test dans `microSD/P4/firmware/`. Le simulateur peut y créer des sauvegardes. Il ne communique avec aucun port série. Le démarrage sélectionne un binaire vérifié sans exécuter son code.

## Compilation

Depuis la racine du projet Recovery, utiliser PowerShell, LLVM-MinGW, CMake, Ninja et IDF_PATH. Définir LVGL sur les sources 9.4.0 de LVGL et SDL sur le dossier x86_64-w64-mingw32 de [SDL2 2.32.10 MinGW](https://github.com/libsdl-org/SDL/releases/tag/release-2.32.10). SHA-256 de SDL2-devel-2.32.10-mingw.tar.gz vérifié au téléchargement, 83a5d74012311edc3c0d40ea6faecbe57ad692aa033fa5dc273cc937e3938ff2.

```powershell
cmake -S sim -B E:/p4-ui -G Ninja "-DLVGL=$env:LVGL" "-DSDL=$env:SDL" -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ -DCMAKE_BUILD_TYPE=Release
cmake --build E:/p4-ui
E:/p4-ui/recovery-ui.exe
```

## Validation

Lancer `E:/p4-ui/recovery-ui.exe --test` depuis un dossier jetable contenant uniquement les deux BIN de référence dans microSD/P4/firmware sous les noms Meck-092-WiFi.bin et JARVIX-demo.bin. Le test écrit preview.bmp dans ce dossier. Le catalogue est limité aux deux empreintes du projet.

Test réussi sous SDL en affichage virtuel avec événements souris. La séquence monte la carte, sélectionne Meck, refuse l'appui court, installe après maintien, vérifie le démarrage simulé, remplace par JARVIX et restaure Meck. Les 100 alternances du banc de stockage ont aussi réussi séparément. La copie PC utilise des appels synchrones. Elle ne mesure ni les délais FreeRTOS ni les performances du bus SDMMC.

Le BIN factory R1.2 de 850672 octets a passé les contrôles de tests/verify.py. Son SHA-256 complet est a0295be8df351d4748cb18d241025cb89ae21dead72a2571566e9a6a2a0e8d1b. Le binaire n'est pas une image fusionnée. Ne pas flasher.
