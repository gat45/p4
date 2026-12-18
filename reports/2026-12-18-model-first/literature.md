# P4 — revue arXiv, priorité au modèle
Date : 2026-12-18 (Europe/Paris).
Périmètre : modèles autoregressifs spécialisés, récurrence et partage, quantification basse précision, apprentissage et déploiement MCU. Recherche ciblée jusqu'en décembre 2026, non exhaustive. Audit_mode: parallel-subagents (3 axes, synthèse et vérification par le parent). Sources primaires : abstracts et passages ciblés de prépublications arXiv; statut de publication et compte de citations non confirmés pour tous. Affiliations non vérifiées systématiquement; aucune affirmation bibliométrique. Product: Chat; execution_location: hébergée; capabilities_used: web arXiv, shell NumPy, GitHub. Pas de matériel disponible.

## Sommaire

- [1. Architectures et partage](#1-architectures-et-partage)
  - [MobileLLM](#mobilellm)
  - [minGRU](#mingru)
  - [Mamba Griffin Samba](#mamba-griffin-samba)
  - [Zoology](#zoology)
  - [Modèles à boucles](#modèles-à-boucles)
- [2. Quantification basse précision](#2-quantification-basse-précision)
  - [ParetoQ](#paretoq)
  - [BitNet et BitNet Reloaded](#bitnet-et-bitnet-reloaded)
  - [Tequila et TernaryLLM](#tequila-et-ternaryllm)
  - [GPTQ AWQ LQER](#gptq-awq-lqer)
  - [LLM-QAT et bitnet.cpp](#llm-qat-et-bitnetcpp)
- [3. Apprentissage et contrôle](#3-apprentissage-et-contrôle)
  - [TinyStories et SmolLM2](#tinystories-et-smollm2)
  - [Distillation et apprentissage sur sorties](#distillation-et-apprentissage-sur-sorties)
  - [JEPA et contre-preuve](#jepa-et-contre-preuve)
  - [Auto-entraînement et dégradation](#auto-entraînement-et-dégradation)
  - [Appels structurés](#appels-structurés)
- [4. Déploiement MCU](#4-déploiement-mcu)
  - [Deeploy](#deeploy)
  - [Espressif](#espressif)
  - [Kroko sur ESP32-P4](#kroko-sur-esp32-p4)
- [5. Critique et décision P4](#5-critique-et-décision-p4)
- [6. Limites de la recherche](#6-limites-de-la-recherche)

## 1. Architectures et partage

### MobileLLM
Liu et al. (2024-02) montrent un gain de l'architecture profonde/étroite, du partage embedding et GQA sur 125M/350M. Répéter des blocs immédiatement partage les paramètres uniques, mais ajoute des opérations. Gains rapportés de .7/.8 point après répétition; annexe E : effet décroissant quand la répétition augmente. Pas un résultat microcontrôleur.
```
we reuse the input embedding weights as the output fully connected layer weights

Nous réutilisons les poids de l'embedding d'entrée pour la couche de sortie.
```
[MobileLLM (2024/02), §2.2.3 et annexe E]
Liu, Zechun et al. MobileLLM. arXiv. https://arxiv.org/abs/2402.14905 ; texte https://arxiv.org/html/2402.14905v2

### minGRU
Feng et al. simplifient GRU/LSTM en retirant la dépendance récurrente des gates. Dans la suite Shakespeare, pertes 1.548 (minGRU), 1.555 (minLSTM), 1.575 (Mamba), 1.547 (Transformer). Le modèle de langue comprend aussi convolution et MLP; ne pas attribuer la performance à la cellule seule.
```
use fewer parameters than their traditional counterparts

utilisent moins de paramètres que leurs variantes traditionnelles
```
[minGRU (2024/10), abstract et §4]
Feng, Leo; Tung, Frederick; Ahmed, Mohamed Osama; Bengio, Yoshua; Hajimirsadeghi, Hossein. Were RNNs All We Needed? arXiv. https://arxiv.org/abs/2410.01201

### Mamba Griffin Samba
Gu et Dao (2023-12) utilisent un état sélectif dépendant de l'entrée; pas de garantie de rappel exact à état constant.
```
selectively propagate or forget information

propager ou oublier sélectivement l'information
```
[Mamba (2023/12), abstract]
Gu, Albert; Dao, Tri. Mamba: Linear-Time Sequence Modeling with Selective State Spaces. arXiv. https://arxiv.org/abs/2312.00752

De et al. (2024-02) combinent récurrence linéaire à gates et attention locale.
```
mixes gated linear recurrences with local attention

combine les récurrences linéaires à gates et l'attention locale
```
[Griffin (2024/02), abstract]
De, Soham et al. Griffin. arXiv. https://arxiv.org/abs/2402.19427

Ren et al. (2024-06) évaluent un hybride Samba 3.8B entraîné sur 3.2T tokens; rappel long et accélération sur leur matériel. Pas un résultat P4.
```
precisely recall recent memories with the attention mechanism

rappeler précisément les mémoires récentes avec l'attention
```
[Samba (2024/06)]
Ren et al. Samba: Simple Hybrid State Space Models for Efficient Unlimited Context Language Modeling. arXiv. https://arxiv.org/abs/2406.07522

### Zoology
Arora et al. (2023-12) comparent 17 modèles (70M à 1.4B). Le rappel explique 82% de l'écart de PPL étudié entre convolution à gates et attention. Une attention 70M bat une gated-conv 1.4B sur MQAR; hybride sparse referme 97.4% de cet écart.
```
82% of the gap is explained by each model’s ability to recall information

82 % de l'écart s'explique par la capacité de rappel de chaque modèle
```
[Zoology (2023/12), abstract]
Arora, Simran et al. Zoology: Measuring and Improving Recall in Efficient Language Models. arXiv. https://arxiv.org/abs/2312.04927

### Modèles à boucles
Marchenko et al. (2026-09) rapportent sur LoopLM 1.4B/310B tokens un gain vs dense apparié en paramètres et données. Ne pas transférer le gain aux petits RNN.
```
outperforms a parameter-matched dense model trained on the same data and token budget

surpasse un dense comparable en paramètres, données et budget de tokens
```
[Closing the Loop (2026/09)]
Marchenko et al. Closing the Loop. arXiv. https://arxiv.org/abs/2610.00673

Chandradevan et Ghosh (2026-12-10) : 52827 requêtes, les boucles améliorent les faits isolés sans résoudre la composition latente de deux faits; petits sous-ensembles conditionnés difficiles.
```
conditioned composability fails to surpass dense baselines

la composabilité conditionnée ne dépasse pas les références denses
```
[Depth Without Composition (2026/12)]
Chandradevan; Ghosh. Depth Without Composition. arXiv. https://arxiv.org/abs/2612.17704

Nain et al. (2026-12-13) comparent la réduction de boucles et le pruning partiel de couches à 25% de calcul économisé. Baisse moyenne .1–1.4 points contre 14–42 points dans presque tous les cas de pruning partiel; sans recovery training initial.
```
Loop removal costs far less than layer pruning

retirer des boucles coûte moins cher en qualité que l'élagage de couches
```
[The Cost of Pruning Looped Language Models (2026/12), abstract]
Nain, Aakash Kumar; Thakur, Ayush; Sharma, Anmol. arXiv. https://arxiv.org/abs/2612.20448

## 2. Quantification basse précision

### ParetoQ
Liu et al. (2025-02) comparent 1/1.58/2/3/4 bits et situent une transition de comportement entre 2 et 3 bits. 600M ternaire dépasse un ancien modèle ternaire 3B. Leur recette de formation répartit environ 90% FP puis 10% QAT; ce ratio est dépendant de leurs expériences, pas optimalité P4.
```
For 3-bits and above, the fine-tuned models stay close to their original pre-trained distributions

À 3 bits et au-delà, les modèles ajustés restent proches de leurs distributions initiales.
```
[ParetoQ (2025/02), abstract et §2.2]
Liu, Zechun et al. ParetoQ. arXiv. https://arxiv.org/abs/2502.02631

### BitNet et BitNet Reloaded
Ma et al. (2024-02) : à 100B tokens, 700M FP16 PPL12.33 contre 12.87 ternaire, à 3B 10.04 contre 9.91; voir table, pas parité en toutes tailles.
```
starts to match full precision LLaMA LLM at 3B model size

commence à rejoindre la pleine précision LLaMA à trois milliards de paramètres
```
[BitNet b1.58 (2024/02), table 1]
Ma, Shuming et al. arXiv. https://arxiv.org/abs/2402.17764

Nielsen & Schneider-Kamp (2024-07) étudient 6–48M; à 6M PPL 77.8 FP contre 116.6 ternaire; à 24M ternaire 36.3 vs 12M FP 36.7. Largeur, embeddings, nombre de paramètres et bitwidth sont distincts.
```
needing approximately the double size of hidden layers to achieve performance comparable to 16-bit

nécessite approximativement de doubler la largeur cachée pour une performance comparable au 16 bits
```
[BitNet Reloaded (2024/07), §4]
Nielsen; Schneider-Kamp. BitNet b1.58 Reloaded. arXiv. https://arxiv.org/abs/2407.09527

Le rapport BitNet b1.58 2B4T concerne 2 milliards de paramètres, 4T tokens. Résultats CPU/GPU, pas MCU.
[Ma et al. (2025/04)] https://arxiv.org/abs/2504.12285

### Tequila et TernaryLLM
Huang et al. (2025-09) traitent les poids ternaires coincés en zone morte; Llama3.2 1B : six tâches moyenne 47.1% contre 44.5% absmean et 50.2% BF16. Entraînement 10B tokens sur GPU, pas P4.
```
repurposing them as dynamic biases

les réaffecter comme biais dynamiques
```
[Tequila (2025/09), table 1]
Huang et al. arXiv. https://arxiv.org/abs/2509.23809

Chen et al. (2024-06) apprennent échelle et décalage ternaires. Llama3-8B W1.58A16 60% sur tâches, contre 51.8% DB-LLM W2A16 et 68.6% FP16; C4 PPL 13.4 vs 19.2 (FP16 9.2).
```
Dual Learnable Ternarization (DLT), which enables both scales and shifts to be learnable

ternarisation à double apprentissage, échelles et décalages apprenables
```
[TernaryLLM (2024/06), tables 1 et 5]
Chen et al. arXiv. https://arxiv.org/abs/2406.07177

### GPTQ AWQ LQER
GPTQ approxime l'information d'ordre 2, testé sur grands LLM 3/4 bits, pas garantie ternaire.
```
based on approximate second-order information

fondé sur une information approximative du second ordre
```
[GPTQ (2022/10)]
Frantar et al. arXiv. https://arxiv.org/abs/2210.17323

AWQ exploite la distribution des activations; préserver les canaux saillants permet des gains. Kernels TinyChat GPU (pas ESP32).
```
refer to the activation distribution, not weights

consulter la distribution des activations et non celle des poids
```
[AWQ (2023/06)]
Lin et al. arXiv. https://arxiv.org/abs/2306.00978

LQER ajoute correction bas rang pondérée par activations, W4A8, Llama2-7B PPL5.69 vs5.48 FP16; résidu ≠ gratuit.
```
combines quantization and low-rank approximation to recover the model capability

combine quantification et approximation bas rang pour récupérer la capacité du modèle
```
[LQER (2024/02)]
Zhang et al. arXiv. https://arxiv.org/abs/2402.02446

### LLM-QAT et bitnet.cpp
Liu et al. distillent à partir de générations du modèle professeur, Llama 7/13/30B jusqu'à 4 bits. KV cache aussi quantifié.
```
We observe large improvements over training-free methods, especially in the low-bit settings.

Nous observons de fortes améliorations contre les méthodes sans entraînement, surtout à basse précision.
```
[LLM-QAT (2023/05), abstract]
Liu, Zechun et al. arXiv. https://arxiv.org/abs/2305.17888

Wang et al. (2024-10) bitnet.cpp : 700M ternaire natif, 1000 prompts, jusqu'à 100 tokens, sorties identiques au même checkpoint ternaire de référence. Accélérations CPU x86/ARM, aucun benchmark P4.
```
fast and lossless inference of ternary BitNet b1.58 LLMs on CPUs

inférence rapide et sans perte numérique de ces LLM ternaires sur CPU
```
[bitnet.cpp (2024/10), §3.2]
Wang et al. arXiv. https://arxiv.org/abs/2410.16144

## 3. Apprentissage et contrôle

### TinyStories et SmolLM2
Eldan et Li (2023-05) montrent la cohérence narrative dans un domaine synthétique restreint sous 10M paramètres. Leur 1M à 8 couches échoue aux prompts factuels du test manuel; 33M en résout la majorité.
```
below 10 million total parameters

moins de dix millions de paramètres
```
[TinyStories (2023/05), abstract et §5]
Eldan, Ronen; Li, Yuanzhi. arXiv. https://arxiv.org/abs/2305.07759

SmolLM2 (Ben Allal et al., 2025-02) modèle 1.7B, environ 11T tokens; mélange progressif web, maths, code et instruction. Résultat à grande échelle, pas une recette optimale pour microcontrôleur.
```
using a multi-stage training process that mixes web text with specialized math, code, and instruction-following data

processus d'entraînement progressif combinant web, mathématiques, code et instructions
```
[SmolLM2 (2025/02)]
Ben Allal, Loubna et al. arXiv. https://arxiv.org/abs/2502.02737

### Distillation et apprentissage sur sorties
Kim et Rush (2016-06) distillation séquence pour traduction; avec pruning, étudiant -13× paramètres pour -.4 BLEU. Ce n'est pas le même résultat que leur meilleur étudiant 10× plus rapide.
```
two novel sequence-level versions of knowledge distillation

deux nouvelles variantes de distillation au niveau séquence
```
[Sequence-Level KD (2016/06)]
Kim, Yoon; Rush, Alexander. arXiv. https://arxiv.org/abs/1606.07947

GKD expose l'étudiant à ses propres sorties, contrôlées par professeur. Pas de garantie si le professeur manque ou le domaine diffère.
```
GKD trains the student on its self-generated output sequences

GKD entraîne l'étudiant sur ses séquences générées
```
[GKD (2023/06)]
Agarwal et al. arXiv. https://arxiv.org/abs/2306.13649

MiniLLM (Gu et al., 2023-06) distillation par KL inverse testée de 120M à 13B, instruction-following.
```
reverse KLD, which is more suitable for KD on generative language models

KL inverse, proposée comme plus adaptée à la distillation de modèles génératifs
```
[MiniLLM (2023/06)]
Gu et al. arXiv. https://arxiv.org/abs/2306.08543

### JEPA et contre-preuve
Huang, LeCun, Balestriero (2025-09) LLM-JEPA joint CE et cosinus entre deux vues, mêmes poids, trois passes d'apprentissage; gains rapportés sur plusieurs benchmarks, pas d'inférence additionnelle.
```
the main current bottleneck is the 3-fold compute cost during training

le principal goulot actuel est le coût de calcul triple pendant l'entraînement
```
[LLM-JEPA (2025/09), discussion]
Huang, Hai; LeCun, Yann; Balestriero, Randall. arXiv. https://arxiv.org/abs/2509.14252

Sengupta (2026-05-14) compare 22 auxiliaires sur Llama3.2-1B NL→regex. Aucun gain exact-match ne survit correction multiple, bien que courbure et variance changent. Réplication full FT n=5 : +.04 point TURK p=.96 et +.52 SYNTH p=.28. Ne réfute pas tout JEPA.
```
Hidden-state representation work and decoded-task accuracy are therefore weakly coupled in this regime

La géométrie des états cachés et l'exactitude décodée sont faiblement couplées dans ce régime.
```
[Representation Without Reward (2026/05), abstract]
Sengupta, Biswa. arXiv. https://arxiv.org/abs/2605.15394

### Auto-entraînement et dégradation
STaR sélectionne les rationales aboutissant à des réponses correctes; exactitude de réponse n'implique pas chaque étape correcte.
```
fine-tune on all the rationales that ultimately yielded correct answers

ajuster sur les raisonnements qui aboutissent aux réponses correctes
```
[STaR (2022/03)]
Zelikman et al. arXiv. https://arxiv.org/abs/2203.14465

Gerstgrasser et al. (2024-04) constatent que l'accumulation de données réelles et synthétiques évite l'effondrement dans leurs tâches expérimentales; remplacer les originaux peut le provoquer.
```
accumulating the successive generations of synthetic data alongside the original real data avoids model collapse

accumuler les générations synthétiques avec les données originales évite l'effondrement dans leurs expériences
```
[Is Model Collapse Inevitable? (2024/04)]
Gerstgrasser et al. arXiv. https://arxiv.org/abs/2404.01413

### Appels structurés
Ray (2026-05-20) sur 15000 générations de modèles 0.5–1.7B, contrainte dure schema 61.5→100% valide mais 19.7→11% exactitude; appel calendrier Qwen1.5B 91.5% exécutable vs 48%, 100% valide dans les deux. Ne pas prendre la conformité syntaxique pour compréhension.
```
reason free, constrain late

raisonner librement puis contraindre le format tardivement
```
[The Constraint Tax (2026/05), abstract]
Ray, Jaideep. arXiv. https://arxiv.org/abs/2605.26128

Chavan (2026-09) 5 modèles .6–4B, 14 tâches, conformité 78.6–92.9→100%, gouffre sémantique multiétape demeure.
```
Schema conformance is necessary but not sufficient for semantic correctness

la conformité au schéma est nécessaire mais insuffisante pour la correction sémantique
```
[Constrained Decoding Eliminates Structural Failures (2026/09)]
Chavan. arXiv. https://arxiv.org/abs/2609.23742

## 4. Déploiement MCU

### Deeploy
Scherer et al. (2024-08) TinyStories d64, 16 têtes, 8 couches, FFN256, W8A8, Siracusa (8 RV32 + NPU N-Eureka, mémoire poids dédiée). Sur 256 pas : 340 tok/s, 490 µJ/token; transfert/marshaling 40% du temps autoregressif; NPU +19% seulement pour ce mode.
```
average throughput of 340 Token/s

débit moyen de 340 tokens par seconde
```
[Deeploy (2024/08), §VI]
Scherer, Moritz et al. arXiv. https://arxiv.org/abs/2408.04413 ; texte https://arxiv.org/html/2408.04413v1

### Espressif
Documentation officielle (consultée 2026-12-18), ESP32-P4 double cœur RISC-V jusqu'à 400MHz suivant révision, 768KB on-chip SRAM, LP; variantes PSRAM 16/32MB. Les budgets utilisables dépendent du module, IDF, pile, audio, cache, vidéo et autres consommateurs. Pas de NPU dédié similaire à Siracusa.
[Espressif, fiche SoC] https://www.espressif.com/en/products/socs/esp32-p4/datasheet
[Espressif, memory map] https://developer.espressif.com/blog/2024/08/esp32-memory-map-101/

### Kroko sur ESP32-P4
Boumedine (2026-10-28) a porté un transducteur ASR 65.7M sur ESP32-P4, deux cœurs 400MHz et 32MB PSRAM, poids 26.65MB en 2/4 bits avec GPTQ, groupes tournés Hadamard, activations INT8/INT16. Temps de .90s par segment de 1.28s, WER anglais 4.34/10.26% contre 3.94/9.17% int8. C'est de l'ASR par blocs, pas de la génération LLM token par token. 19.63MB reste leur meilleur essai de compression vers 16MB; énergie non mesurée.
```
A C engine with hand-written PIE kernels processes each 1.28 s chunk of audio

Un moteur C avec kernels PIE écrits à la main traite chaque segment audio de 1,28 s.
```
[Kroko sur P4 (2026/10), abstract]
Boumedine, Billal. Streaming Speech Recognition on a Microcontroller: a 65.7M-Parameter Transducer in 2 and 4 Bits on the ESP32-P4. arXiv. https://arxiv.org/abs/2610.38739 ; HTML non accessible lors de cette lecture, abstract consulté.

CODE_CONFIRMED (lecture source, pas reproduction) : dépôt https://github.com/BoumedineBillal/esp32-pie-asr/tree/c5700f3b8da32df75167e661abc8b835e29ffa9f ; README annonce version française v1.2 le 11 décembre 2026, poids chargés microSD, SRAM interne libre 121KB pour ASR anglais seul. Fichiers inspectés : pieasr/src/kernels/linear_pie.c (LUT2/4, tuiles, double cœur, buffers SRAM, Hadamard/quant activation), pieasr/src/kernels/pie/tile.S (chargements 128-bit, MAC INT8, accumulation INT32). Apache-2.0 sur les fichiers; pas de copie, intégration ni compilation. Piste de portage indépendante : kernel P4 dédié 2-bit/4-bit, tester INT3 séparément; groupe Hadamard et précision de l'échelle ne sont pas ceux de notre format ternaire G32. Ne pas transférer la WER ou le débit ASR en tok/s. La cohabitation LLM+ASR 26.65MB+runtime sur 32MB est une hypothèse non démontrée. Vérifier RAM/PSRAM et arbitrage, éventuellement ASR sur autre appareil.

## 5. Critique et décision P4

Les éléments suivants sont des hypothèses et propositions du projet, **pas des affirmations des auteurs**. D2 spectral et SOSC restent métriques de recherche facultatives; D2 P4 est autre chose (variance/covariance). Pas de normalisation 1.04 ou alpha universel, ni garde imposée par une métrique latente. La sélection se fait sur langue, rappel, exactitude de tâche et coût matériel complet. La CE next-token reste objectif principal. Garde des outils séparée. SOUP génération de données (MakazhanAlpamys/Soup) ≠ Model Soups moyenne des poids. Ni l'un ni l'autre n'est une obligation.

Plan : comparer Transformer dense, largeur, profondeur partagée, GRU liée et cellule minGRU-bornée; prochain test à budget égal en octets, puis minGRU + attention glissante, gating, mémoire externe séparée. GQA réduit K/V sous condition d'architecture; carrelage et cache doivent être mesurés. Une répétition de bloc économise poids uniques, pas MAC ni état KV des répétitions. Les modèles récurrents économisent état mais pas forcément mémoire totale ni rappel. Rester simple jusqu'aux preuves.

## 6. Limites de la recherche
Revue de plus de vingt sources ciblées en trois axes; pas exhaustive de toutes les archives arXiv. Métadonnées de citation, affiliations et textes intégraux non contrôlés exhaustivement. Prépublications 2026 : résultats auteurs, pas réplications. Aucun débit, énergie ou RAM réelle P4 déduits des systèmes publiés. Aucun modèle de production promu. Voir README pour les tests locaux et leurs limites.
