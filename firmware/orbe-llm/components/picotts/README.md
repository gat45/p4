# PicoTTS local (DiUS esp-picotts)

Composant copié depuis https://github.com/DiUS/esp-picotts (branche par défaut au 18/12/2026).
Licences : Apache-2.0 (DiUS, dans les en-têtes) et SVOX AG (moteur `pico/lib`).
Voir `LICENSE`.

Seules les ressources françaises `pico/lang/fr-FR_ta.bin` et
`pico/lang/fr-FR_nk0_sg.bin` sont gardées. La langue est fixée par
`CONFIG_PICOTTS_LANGUAGE_FR_FR=y` et les ressources sont intégrées à
l'application (`CONFIG_PICOTTS_RESOURCE_MODE_EMBED=y`) dans
`firmware/orbe-llm/sdkconfig.defaults`. Changer de langue exige de recopier les
autres fichiers de `pico/lang/`.
