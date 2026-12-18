# Intégration firmware Muse (composant)
Ce composant utilise le runtime canonique `../../firmware/orbe-llm/main`; garder l'arborescence ou adapter explicitement les chemins lors d'une copie dans un autre dépôt.
API : `lang_model_init()`, `lang_model_generate(const int *prompt_ids, int n_prompt, int *out_ids, int max_new)`, `lang_model_reset()`, `lang_model_deinit()`.
Pré-tokeniser côté hôte. Un seul propriétaire par session, tableaux de sortie de taille max_new et indépendants du prompt. Sur retour négatif, ignorer la sortie. L'état PSRAM est réservé à l'initialisation. Ne pas exécuter depuis un callback audio.
Intégration Muse/ESP-IDF non compilée ni testée sur matériel ici. Le composant ne raccorde pas seul SNN, audio ou réseau.
