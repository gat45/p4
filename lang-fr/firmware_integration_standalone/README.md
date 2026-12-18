# Diagnostic LLM standalone ESP32-S3
Réutilise le runtime canonique `../../firmware/orbe-llm/main`. Projet ESP-IDF avec main/CMakeLists.txt. Préserver l'arborescence du dépôt. PSRAM nécessaire; config flash/PSRAM à adapter à la carte.
```sh
idf.py set-target esp32s3
idf.py build
```
Aucun build IDF ni flash vérifié ici. Démo de tokens Q8, ni SNN, ni audio/BT/LoRa/Wi-Fi raccordés. Garde des ressources et API décrites dans le README canonique.
