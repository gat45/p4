# Réparation P4 et quantification du Transformer réel — 18/12/2026
Base : https://github.com/gat45/p4/tree/0b476be0dd742561b7cd692dbd9339e9f8bcd805. Périmètre moteur de langage et intégrations associées, pas recovery/TFT. Poids Q8 réels : blob b7fea71983dca695241eb416fa3a18d1e910a38b, 1 198 416 octets source. Corpus 1000 récits : blob 221a83d1c41a55adf3de94fb2a5deb4144155911. Empreintes vérifiées.

## Corrections
- CMake ne référence plus world_guard.c absent. Tables et état Transformer dans une seule unité. Cache KV et logits réservés une fois en PSRAM; validation de l'état, IDs, pointeurs, tailles et contexte avant génération. Sur erreur de génération, reset de session, retour -2, ignorer sortie partielle. Entrée invalide ne modifie pas état.
- Réel contrôle du plus grand bloc interne/DMA et allocation contiguë du cache. Garde avant chaque token; pas une réservation de temps CPU. Pile app_main à 16 KiB, high-water mark non mesuré sur carte.
- Trois intégrations réutilisent les sources canoniques; garder l'arborescence. Standalone devient projet IDF. API IDs int cohérente, prompt diagnostic vérifié [527,374,795]. Pas de tokenizer C ni audio/SNN/radio raccordés à cette démo.
- Speculative : comparaison exacte tokenizer, encode/decode teacher seul si vocabs incompatibles; absence draft, lots invalides et timeout déclenchent repli; limites de contexte et sortie strictes. Exactitude greedy, pas d'échantillonnage probabiliste ni de gain de débit démontré.
- V2 : capteurs NULL rejetés, taux [0,1] finis, commit position/SNN/route après succès. Scratch, logits partiels et KV du slot non commité peuvent changer; l'appelant ignore les logits sur erreur. V3 distingue clairement proxy token modulo 4 et contrôle entrée nulle; pas de capteurs physiques ou entraînement V3 relancé.
- Routeur : classification de recherche conservée; tool_candidate ajoute abstention sur demande non explicite, ambiguë ou négative. Aucun outil exécuté. Autorisation et intégration à réaliser; précision générale non remesurée. Les trois faux positifs historiques sont refusés dans le test à classe forcée.
- Export : littéraux FP32 valides; les fonctions experts Q8 refusent les bits non pris en charge. Nouvel exporteur packed ternaire/INT3/INT4, Q8 de référence préservé.

## Résultats vrais poids — 327 840 paramètres
Requantification à partir de Q8 entraîné, **pas** FP32 ni QAT. BPE 1024 reconstruit uniquement sur les 900 récits d'entraînement selon le script du dépôt. Le prompt de référence correspond, et les mesures Q8 historiques arrondies sont reproduites (4,87213 b/token, 1,73964 b/octet, top1 27,67%). Le checkpoint et tokenizer originaux complets ne sont pas inclus; identité exacte non directement prouvée.
Même test sur 100 récits réservés, 1046 fenêtres, 66 944 tokens cibles et 187 487 octets. SVD/FID ou SNN/SSM non impliqués dans ce Transformer. Quantification par ligne avec 33 facteurs d'échelle (MSE des poids, aucune sélection sur test). Normes/biais restent Q8. Ternaire {-1,0,+1} empaqueté sur 2 bits physiques, INT3 7 niveaux, INT4 15 niveaux. Scales FP32. 
| format | payload octets | réduction Q8 | PPL | bits/token | top1 | KL Q8 | accord top1 Q8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Q8 |340340|0%|29.2858|4.87213|27.6709%|0|100%|
| ternaire |96116|71.7588%|85.6746|6.42080|15.7415%|1.015445|31.5876%|
| INT3 |136820|59.7990%|35.8701|5.16471|24.7864%|.197128|61.0540%|
| INT4 |177524|47.8392%|30.7789|4.94387|26.8568%|.048723|78.4312%|

REPRODUCED : deux exécutions identiques octet pour octet (quant_results.json, SHA256 736194f463a7dbddb9e2590e3c74ababe7844ea6eb41208907c3e9c2d1b64931). Quatre formats 154/154 argmax C/Python chacun; max écart logits 5,73e-6 (26 vecteurs référence + deux fenêtres test). Cela valide le runtime par rapport à chaque variante, pas la qualité de langue. Ternaire PPL 2,93× Q8; INT3 +22,48%; INT4 +5,10%. Payload inclut échelles, hors alignement/firmware/linker. Cache et logits identiques, 151556 octets ABI hôte. Aucun débit ou gain RAM physique revendiqué.
Choix : Q8 reste défaut, INT4 candidat qualité, INT3 expérimental; ternaire PTQ non retenu si qualité prioritaire. Ternaire QAT/distillation ou précision mixte restent à comparer. Dépaquetage C portable, non optimisé. Les fenêtres utilisées ici pour comparaison ne doivent pas être le seul test final après sélection.

## Non-régression
- Baseline et nouveau Q8 : 26/26, max écart 2,861e-6. Allocation refusée, appels avant init, fragmentation, interruption, contexte plein, validation paramètres, reset/rejeu et deinit testés.
- Syntaxe C stricte avec stubs ESP : quatre intégrations. ASan+UBSan Q8 et V2; LeakSanitizer désactivé car ptrace incompatible dans cet environnement. Suite hôte normale également exécutée.
- 300 comparaisons greedy simulées (draft parfait/incorrect, timeout, mauvais lot et ID), mapping incompatible de taille égale, test teacher Q8 réel; aucun transport C6 réel.
- V2 : 7 unittest Python et runtime C sur header généré d'une initialisation synthétique (V64,T8,d32,L2); reset, capteur NaN/null/hors plage, taux invalides, dépassement et replay. Pas de modèle V2 entraîné dans l'arbre. Test orbe_session dépend de orbe_session.h absent; non exécuté.
- 15 fonctions existantes sans fixture +7 avec fixtures explicites (BPE, corpus, MLP/GRU export C, sérialisation). Suite pytest complète non exécutée, pytest absent; cinq tests MLP à fixture pytest restent ouverts. Test politique routeur, syntaxe Python exporteurs/V3 et logs inclus.
- Python 3.12.16, NumPy 2.3.5, cc, BLAS/OMP 1 thread. Rejouer depuis racine avec bash lang-fr/tests/host/run.sh. Puis cd lang-fr et OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python quant_transformer.py --out /tmp/quant_p4. Artefacts compilés et en-têtes générés hors Git.

## Reste à vérifier
Build ESP-IDF P4/S3, C6 physique, radio, audio, latences p50/p95, énergie, pile, heap et coexistence. Aucun flash. Le P4 doit rester autonome et draft C6 optionnel. Pas de test réel du partage FID SNN/SSM/RNN/Transformer ni de gain SOSC sur ce firmware. Les résultats décrivent ce Transformer, et non tous les modèles. Pour améliorer le ternaire, repartir de FP32 et QAT; utiliser un autre corpus de validation. Verdict : correctifs et mesures hôte acceptés dans leur périmètre, architecture complète À RÉVISER. 
