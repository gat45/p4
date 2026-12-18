# ORBE: mémoire N-gram / Engram et experts déportés P4-C6
17 décembre 2026. Extension de P4_HARDWARE_CO_DESIGN.md et C6_ORBE_NOFLASH.md. Aucun changement C6 ou flash P4. Claude : prompt caching documenté, aucune preuve d'Engram interne.

## Expérience réelle N-gram
Corpus existant 900 train + 100 held-out, hash 743722d08f1ccad03282cb9b0f9fef3809437a4b45b19bff18ad8b9d86fc2a71, 65 184 tokens / 182 611 octets de test. Fusion V1 checkpoint Q4 seed0, pas de réentraînement. Préfixes causaux de 1 à 3 tokens (V=1024), compte train seulement, entry top-1 par contexte avec hit>=3 et confiance>=.3. 18 902 entrées admissibles, tri par nombre de hits puis confiance, troncature. Enregistrement little-endian 8 octets (clé exacte 32 bits dont ordre deux bits, token 16 bits, confiance 8 bits, count 8 bits). Lookup par recherche binaire, pas O(1). Mélange p'=(1-w)*pLM+w*onehot(candidate), w=alpha*confiance, alpha .25 ou .5 prédéfinis; sans entrée w=0. Pas de spéculation ici, modifie la distribution. Les résultats alpha .5 ci-dessous sont descriptifs, ne pas sélectionner modèle définitivement sans un second test indépendant. Le tokenizer V2 4096 nécessitera clé plus large ou hashing avec contrôle collision.

| Table | Octets | Couverture | Précision draft sur hit | Accord top1 LLM sur hit | b/o mix .5 | top1 mix .5 |
|---|---:|---:|---:|---:|---:|---:|
| none |0|0|—|—|2.3169587|15.6695%|
|4096|32768|41.15%|52.98%|36.63%|2.0588295|27.8182%|
|8192|65536|48.32%|53.41%|33.40%|1.9878557|30.9033%|
|16384|131072|53.75%|53.96%|31.21%|1.9272456|33.4607%|

128 KiB + V1 weights=330528 octets, stockage non RAM runtime total. -16.82% b/o, +17.79 points top1. 195552/195552 parités C/Python lookup sur les trois tables. C99 -O3 -Wall -Wextra -Werror. Temps C via ctypes inclut overhead Python, ne pas extrapoler P4. Pas de C mélange logits testé ; à intégrer. Pas de mesure génération multi-token, raisonnement, dialogue ni vitesse P4. Les tables binaires générées sont triées et doivent être validées (taille/version/hash tokenizer, intégrité, ordre et bornes) avant chargement, l'API C suppose une table accessible de count*8 octets. Pas upload des bins, régénérables par script.
Commandes depuis projects/orbe/lang-fr:
```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python bench_ngram_lookup.py
```
Résultats artifacts/fusion/ngram_lookup.json. Les résultats de top1 assez élevés concernent le corpus limité et les répétitions de motifs; test de déduplication et corpus FR distinct requis.

## Trois mécanismes distincts
1) N-gram statistique : petit lexique, distribution mixte, gain de score mesuré ci-dessus.
2) Spéculation N-gram / REST / CREST : proposer plusieurs tokens, verifier chacun par target (et méthode de rejet correcte pour sampling), aucune modification de distribution cible; gain vitesse seulement si vérification batch amortit coût. ORBE actuel C decode un token à la fois, donc aucune accélération prouvée. Accord hit 31.2% à 36.6% avec greedy V1 : faible pour draft multi-token, mesurer longueur réellement acceptée.
3) Engram neuronal : hash déterministe n-gram -> embeddings appris, projection gate dépendant du hidden, intégration à latent. DeepSeek code démo (pas modèle entraîné). Tables d =16/32 en Q4 avec échelle FP16 par ligne : 1024x16=10 KiB; 4096x16=40 KiB; 8192x32=144 KiB; 16384x32=288 KiB. Index, collisions, projection et autres poids supplémentaires. Tester multi-head hash avec collision contrôlée, rang réduit, QAT, 2-bit CP/trellis. P4 PSRAM est emplacement privilégié; table statique peut être en SD avec cache pages et préfetch déterministe mais random I/O pénalisant. Les couches Engram sont entraînées avec LM; ne pas assimiler ngram statistique à Engram. Comparer à augmentation paramètres dense/MoE iso stockage/compute, corpus identique, QAT, top1/b/o et tâches agentiques. Pas d'affirmation que le Claude propriétaire utilise Engram; prompt caching public: réutiliser préfixes, pas mémoire neuronale.

## Experts déportés : estimation ORBE-M, d192, expert h128 avec SwiGLU 3 projections
| Type | Matrices par couche | Q4 groupe32 | MAC min par activation | Destination |
|---|---:|---:|---:|---|
| Expert complet |73728|40.5 KiB|73728|P4|
| rang32 |30720|16.875 KiB|30720|P4 ou C6 expérimental|
| rang16 |15360|8.4375 KiB|15360|C6 expérimental|
| rang8 |7680|4.21875 KiB|7680|C6 expérimental|
| mini expert 16->32->8 |768|432 B|768|C6 asynchrone|
| mini SNN 32–64 cellules |256–512 synapses|variable|mesurer spikes|C6 asynchrone|
Les experts ORBE-M sont répartis sur quatre couches : un expert complet sur 4 couches =294912 poids /162 KiB, rang16=61440 /33.75 KiB. Les valeurs sont matrices seules, hors code, scales autres, activations, pile, transport. Le mini expert 16->32->8 n'est pas compatible avec hidden d192; tête spécialisée avec projections, pas remplacement direct d'un SwiGLU.

Lien SDIO : d192 INT8 donne 192 o send +192 o retour hors headers; FP16=384+384; quatre appels par token => 1536 o (INT8) payload; à 10 tok/s=15.36 kB/s. SDIO Hosted utilise blocs 512 octets dans design courant; overhead et contention peuvent dominer même débit faible. Ne pas extrapoler design main à 2.0.17/2.12.3. RTT p50/p95/p99 doit être mesuré, pas déduit du débit brut. Protocole uniquement avec handler C6 autorisé et déjà chargé : version, type, modèle/version, sequence, deadline, length, CRC, quant spec, réponse idempotente, annulation et fallback P4. Pas de code arbitraire envoyé; pas d'OTA. Stock C6 n'expose pas service IA. Un seul propriétaire SDIO (AT ou Hosted). 
Condition de gain synchrone : T_C6_calcul+RTT < T_P4_calcul (si séquentiel). En parallèle avec expert partagé P4, max(T_shared,T_C6+RTT) < T_shared+T_private_local (hors synchronisation). Exemple purement hypothétique 30 MMAC/s P4 et 5 MMAC/s C6, RTT 1 ms: expert complet local 2.46 ms vs distant 15.75 ms; rang16 local .512 ms vs distant 4.072 ms; shared (110592 MAC) 3.686 ms -> distant top1 parallélisé 4.072 vs 4.198 local, gain marginal .126ms avant coûts additionnels; RTT 2ms -> échec. Aucun débit C6 mesuré. Les 160MHz ne sont pas 160 MMAC/s; budget 1% CPU à 160MHz =1.6M cycles/s max, pas 1.6M MAC/s.
 
## Architecture choisie
C6 stock = radio Wi-Fi/BLE et événements, P4 reçoit observations existantes. Expert réseau léger asynchrone sur P4; si nouvel FW C6 autorisé ultérieurement, déporter mini expert ou SNN à 1–10 Hz pour prédiction réseau/énergie/événements, pas hot path token. Réserve mémoire/CPU radio et coex, no malloc callback, mesurer free/min/largest C6 sur FW test, p95 BLE et throughput Wi-Fi. LP C6 20MHz, SRAM LP limitée; accès radio non établi. LP P4 préférable pour surveillance locale; bus et réveil à valider. Aucun C6 reflash maintenant.
P4: LLM + experts partagés et privés + mémoire N-gram/Engram, latents temporels, SIMD PIE/QACC, P4 LP mini-SNN. Préfixes KV mis en cache et invalidation exacte selon tokenizer/modèle/capteurs. Agent skills/RAG SD local. Option experts externes via réseau vers PC/phone uniquement si explicitement sélectionné; ne pas dépendre du réseau pour le fonctionnement local, aucun transfert de prompt/capteurs sans consentement, fallback, authentification, version et délai; service outil/agent est distinct d'un expert FFN déporté.
 
## Sources
- https://arxiv.org/abs/2601.07372 ; https://github.com/deepseek-ai/Engram ; https://github.com/deepseek-ai/Engram/blob/main/engram_demo_v1.py
- https://arxiv.org/abs/2610.21810 (CP 2-bit, résultat sur tables grandes, non P4)
- https://arxiv.org/abs/2211.17192 ; https://arxiv.org/abs/2311.08252 ; https://arxiv.org/abs/2408.04678 ; https://github.com/ggml-org/llama.cpp/blob/master/examples/lookup/lookup.cpp
- https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- https://arxiv.org/abs/2512.03927 ; https://arxiv.org/abs/2507.06567 (distributed MoE edge, non microcontrôleurs)
- https://github.com/espressif/esp-hosted-mcu/blob/main/docs/design/sdio.md ; https://docs.espressif.com/projects/esp-idf/en/v5.1/esp32c6/api-reference/protocols/esp_sdio_slave_protocol.html
- https://github.com/espressif/esp-hosted-mcu/issues/179 ; https://components.espressif.com/components/espressif/esp_hosted/versions/2.12.3/examples/host_peer_data_transfer
