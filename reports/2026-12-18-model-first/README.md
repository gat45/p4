# P4 — modèle d'abord, D2/SOSC facultatifs (18 décembre 2026)

## Décision de projet
Priorité utilisateur : qualité et efficacité du modèle génératif P4. D2 spectral et SOSC restent hypothèses facultatives. D2 P4 (pénalité variance/covariance) est distinct. Aucune des trois ne doit empêcher un meilleur modèle. Ne pas supprimer l'historique ni prétendre réfuter toutes leurs utilisations. Pas de modification du comportement de production, aucun flash. SOUP outil de génération de données ≠ *Model Soups* moyenne de poids.

Base P4 22532f6df97c3d5b556f958a9a690630baddf000. Architecture existante firmware : 327840 paramètres, V1024, d96, L3, contexte64; poids Q8. Le rapport antérieur auto-quant a obtenu PPL29.2858 Q8, 33.9417 INT3 G32 QAT+KD, 50.5735 ternaire G32 QAT+KD, 66944 tokens. Notre nouveau banc part de zéro, corpus train réduit, budget inférieur, vocab/context différents; **ne pas comparer directement ces PPL**. Le nouveau modèle n'a pas battu le checkpoint existant sur son évaluation.

## Sources
Revue arXiv détaillée, plus de 25 publications primaires et sources officielles : [literature.md](literature.md). Trois angles traités par agents puis consolidés; non exhaustive, affiliations/citations bibliométrique non contrôlées exhaustivement. Les résultats publiés ne sont pas nos mesures.

Résultat matériel particulièrement pertinent : https://arxiv.org/abs/2610.38739 et dépôt https://github.com/BoumedineBillal/esp32-pie-asr/tree/c5700f3b8da32df75167e661abc8b835e29ffa9f montrent un ASR 65.7M sur P4 32MB, poids 26.65MB, 0.90s/1.28s. Version française v1.2 annoncée. Code PIE 128bits, LUT2/4, kernels tuilés, INT8 et INT32, alignement, buffers SRAM, Hadamard, deux cœurs. Ce n'est pas un LLM génératif; pas de débit tok/s transposable. Inspecté, non compilé, non intégré. Pas d'ASR 26MB + LLM simultané démontré. Portage kernels comme piste, vérifier licence Apache-2.0 et bit exact; quantifieur du projet différent.

## Banc langue (REPRODUCED)
Modèles sans JEPA, D2, SOSC, sans données synthétiques supplémentaires. CE autoregressive. Six architectures × trois graines 60–62, V512, contexte32, lots8, 128 étapes (32768 tokens traités par bras), même RNG de lots pour même graine, tokenizer sur histoires 0:200, 2351 fenêtres train uniques, dev 760:840 échantillon 128, audit 900:1000 échantillon 256 (8192 tokens). Fenêtres exactes dédupliquées, audit du corpus synthétique déjà exploité historiquement, pas de test externe. Aucun choix selon audit. PTQ de même FP; 2/3/4 bits G32 sur matrices, FP16 échelles, vecteurs FP32; ternaire stocké 2 bits. Suite correction : 24 pas QAT STE vs 24 pas continuation FP et PTQ, mêmes mini-lots et LR .0004. Ce contrôle isole l'effet simulation quantification de l'effet de formation additionnelle. Pas de KD. Pas de comparaison native QAT dès le début. 18 modèles entraînés et 144 évaluations après correction.

Les têtes d'embedding et sortie sont liées dans tous les bras. Transformer partagé : 3 passes du même bloc, gradients sommés avant Adam, pas 3 copies de stockage. 1 couche même nombre de poids uniques; même profondeur large dense, et dense étroit à budget approché, pas FLOPs identiques. La cellule minGRU bornée inspirée de Feng utilise z=sigmoid(xWz+bz), c=tanh(xWc+bc), h'=(1-z)h+zc, sans matrices h→gate. L'article complet inclut convolution et MLP; ceci n'est pas la reproduction. L'état reste borné [-1,1] si initial et candidat bornés; ne pas en déduire rappel, stabilité de gradient ou justesse. Tests dérivées paramétriques et causalité. Sigmoid stable; correction vérifiée en FP64 (erreurs <1.4e-10 sur 3 directions). Test mise à jour poids liés en FP32 (erreurs <4e-5 sur 2 directions). Pas de parité du nouveau runtime C.

Moyenne arithmétique PPL et top1 sur 3 graines; PPL plus bas meilleur. Payload estimé, pas allocation réelle. État récurrent fp16 ou taille KV dense fp16 théorique, pas buffers.

| Modèle | Params uniques | État (o) | INT3 o | FP32 PPL | QAT ternaire PPL | QAT INT3 PPL | QAT INT3 top1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| minGRU borné d72 | 47888 | 144 | 23288 | 135.51 | 151.77 | 135.55 | 9.03% |
| GRU classique d56 | 48168 | 112 | 23496 | 180.57 | 190.48 | 180.15 | 7.42% |
| Transformer d48 L1 | 44976 | 6144 | 21216 | 142.69 | 155.94 | 141.12 | 7.93% |
| Transformer d48 L3 partagé | 44976 | 18432 | 21216 | 148.07 | 157.44 | 144.64 | 7.99% |
| Transformer d48 L3 dense | 82512 | 18432 | 40032 | 140.14 | 146.58 | 135.96 | 8.15% |
| Transformer d32 L3 dense | 42720 | 12288 | 21312 | 162.61 | 170.13 | 158.10 | 7.54% |

QAT vs continuation FP+PTQ : PPL inférieure 18/18 en ternaire et 18/18 INT3 pour ce protocole. Ce n'est pas une domination universelle, ni une preuve de généralisation humaine; graines corrélées par corpus, pas 144 observations indépendantes. Les modèles sont sous-entraînés et top1 faible. Récurrence profondeur : pas de bénéfice PPL dans ce budget léger (144.64 contre 141.12 en INT3 QAT à même stockage). minGRU-borné gagne contre GRU classique; environ 42% moins de paramètres que dense large pour PPL QAT INT3 similaire. La différence de largeur/compute confond partiellement les architectures; comparer à budget d'opérations et temps mesuré ultérieurement.

## Test de changement d'échelle (REPRODUCED)
Après petit banc : suivi explicite sur nouveaux seeds 63–65, V1024, contexte32, 256 pas (65536 tokens traités par bras), même corpus train 0:200 et même tokenizer pour les 3 bras, dev 760:840, autre bande audit 840:900, dédupliquée contre train/dev, pas corpus externe neuf. Modèles ~320–331k paramètres uniques. Pas encore QAT. 9 entraînements et 36 évaluations. Pas de sélection sur nouvel audit. Comparaison de PPL uniquement à l'intérieur de ce banc.

| Modèle | Params | État FP16 (o) | Ternaire o | INT3 o | FP32 PPL | PTQ2 PPL | PTQ3 PPL | PTQ3 top1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Transformer L3 d96 |324768|36864|109632|149952|89.44|128.66|95.04|17.19%|
| Transformer L1 d144 |319248|18432|104544|144288|76.20|131.60|82.24|18.50%|
| minGRU borné d224 |331200|448|108928|150144|55.51|86.20|58.81|21.77%|

minGRU INT3 baisse PPL 38.12% vs L3 et 28.49% vs L1, à paramètres voisins. Les trois graines gagnent dans ce protocole. Le ternaire PTQ du minGRU reste moins bon que son INT3 (86.20 vs 58.81), mais son payload est 27.45% inférieur. Pas de mesure de temps/débit cible, et une PPL plus basse ne prouve ni conversation ni rappel. Un état FP16 de 448 octets n'est pas une RAM totale. Le texte en audit est synthétique et l'entraînement court. Pas de validation C/Python de cette nouvelle cellule, ni export de poids; prochaine étape avant promotion.

## Budget P4, architecture cible
Fiche Espressif https://www.espressif.com/en/products/socs/esp32-p4/datasheet : variantes PSRAM16/32MB. Variante exacte utilisateur non confirmée. Config repo flash16MB, partition model 5168KiB, app10MiB. LLM est à dimensionner selon RAM libre mesurée audio/radio/écran et stockage réellement disponible. Pour N matrices (hypothèse tous coefficients matriciels, G32 échelle FP16, sans padding), payload = N*(b/8 + 2/32). 2 bits stockage ternaire: .3125 o/param; 3 bits .4375 o/param. 1M .3125/.4375 MB, 3M .9375/1.3125 MB, 5M 1.5625/2.1875 MB, 10M 3.125/4.375 MB. Ajouter biais, positions, entêtes, alignement, vocab et runtime. C'est du stockage, pas RAM ni performance. Les répétitions ajoutent compute et cache malgré partage du stockage. 1.585 bits log2(3) est borne informationnelle, non stockage du format actuel. Une LUT de 5 trits/octet peut économiser des octets mais décodeur/coût à mesurer distinctement.

Candidat prioritaire : 331k minGRU borné comme laboratoire, puis 1M→3M→5M avec décision par qualité et coût. Ne pas fixer un nombre de paramètres minimum absolu. La tête langue reste CE, embedding lié. Récurrence + fenêtre attention locale 16/32 pour lutter contre perte de rappel (Zoology). A/B à payload voisin, mêmes données, tokens et temps mesuré; test rappel multi-clés et longues positions, génération française, ALGO sémantique et refus. D2/SOSC désactivés dans baseline. SNN Orbe sensoriel découplé; LP cœur gère veille/capteurs; C6 radio et éventuellement draft si débit de liaison + acceptation rendent bénéfique, jamais imposer un découpage matriciel coûteux. Ne pas transférer la charge LLM ou les poids à C6 par défaut.

Plan d'entraînement : français humain et synthétique revu; tokenizer 512/1024/2048 comparer bits/octet, pas PPL directe; instruction/personnalité/outils avec train/dev/test disjoints par familles. Distillation séquence si tokenizer différent, logits seulement identifiants compatibles, professeur externe contrôlé; QAT ternaire natif vs warmup vs continuation PTQ/QAT à budget identique. Pour ternaire tester échelles apprises, zones mortes, recalibration sur activations, allocation couche/groupe et correction hors inférence (ParetoQ, Tequila, AWQ, GPTQ); aucun seuil spectral comme décideur. Auto-entraînement accumulation validée, replay réel, test de non-régression et rollback; SOUP génération distincte de moyenne. LLM propose outils, vérificateur de sémantique/arguments/politique autorise; schéma strict != exactitude. Ne pas ajouter JEPA avant baseline robuste; test auxiliaire à coût égal si utile.

Prochaine expérience discriminante : export C streaming minGRU avec int8 activations + int32 accumulate, tester bit exact et FP16 état; kernels PIE packed 2/3/4 vs Q8, débit et énergie carte (avec audio), intégration attention locale si rappel insuffisant, formation plus longue et nouveaux jeux réellement externes, QAT natif. Aucun gain du projet réel en production ne peut être déclaré avant cela.
