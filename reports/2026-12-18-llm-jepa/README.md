# P4 — LLM-JEPA, QAT et distillation (expérimentation hôte, 18 décembre 2026)

Base P4 `c4b09c865519d705756aebb3e18c513774a5a000`. La littérature fournie par l'utilisateur suggère un objectif latent à coût d'inférence inchangé. Références primaires :
- Huang, LeCun, Balestriero, LLM-JEPA : https://arxiv.org/abs/2509.14252 et https://github.com/rbalestr-lab/llm-jepa. Même LLM pour deux vues, prédicteur réutilisant les poids et k jetons [PRED], k=0 possible.
- Chen et al., VL-JEPA : https://arxiv.org/abs/2512.10942. Prédiction d'embedding texte, encodeur visuel distinct, objectif contrastif, décodeur seulement quand nécessaire. Les gains publiés ne sont pas ceux du P4.
- Assran et al., I-JEPA : https://arxiv.org/abs/2301.08243 ; V-JEPA 2 : https://arxiv.org/abs/2506.09985.

## Adaptation et critères

Ce banc est une adaptation k=0 inspirée de LLM-JEPA, pas une reproduction du papier. Une seule architecture Transformer et aucune modification du forward d'inférence, du tokenizer, du runtime C ou des en-têtes déployés. Perte totale = poids tâche * CE réponse + poids replay * CE/KD Q8 (KD=0.5 dans le replay) + lambda * moyenne(1-cos(h_demande, h_label)). Vue cible différentiée par les mêmes poids, pas de stop-gradient ni EMA dans ce banc. Backpropagations des deux vues additionnées, normalisation des gradients, QAT avec STE et Adam. Le masque réponse évite d'apprendre le padding; index de dernier jeton réel pour la projection, aucun nouveau jeton spécial. Auxiliaire uniquement à l'entraînement; quatre passes supplémentaires dans notre implémentation naïve (2 forward, 2 forward+backward pour la perte latente). À optimiser si utile.

Maîtres FP32 reconstruits depuis Q8 puis entraînés précédemment, checkpoint local INT3 G32 validé par réexport : SHA256 identique b352185a2a820a18a225c0abff4bdcdfd0f42c669464182fdc58506445a9fbec au candidat public. 144756 octets de payload calculés, processeur hôte; pas une mesure RAM ou vitesse ESP32.

Données synthétiques délibérément simples : huit catégories bénignes de demandes françaises, 12 phrases par catégorie, 6/3/3 phrases train/dev/audit. Les labels sont fixes et connus; formulations disjointes au niveau exact, pas une preuve de généralisation hors distribution ni un benchmark indépendant. Aucun outil exécuté. Replay stories 0:760, ancre 64 fenêtres de stories 840:900 (4096 tokens), déjà vues par le parent Q8 mais séparées des nouvelles itérations. Même lot et RNG par bras, 24 étapes, seed 42 puis 43. Pas d'égalité de coût calcul : l'auxiliaire a des passes supplémentaires. CE réponse et retrieval cosinus sur huit labels mesurent des tâches différentes; pair_cos seul peut augmenter sans séparation utile. Rang effectif de participation mesuré sur requêtes centrées seulement, ne prouve pas l'absence d'effondrement global.

Garde fixée avant test : NLL réponse dev < parent - .001, ancre NLL <= parent+.02, ancre top1 >= parent-.005, rang effectif dev >= 50 % du parent. Noter aussi KL Q8; valeur élevée constitue un contre-signal. Garde d'éligibilité seulement : pas de déploiement. Audit de 24 formulations lu après décision. Première vague : poids tâche .5, lr 2e-4, lambda .5. Seconde vague corrective : poids tâche .15, lr 5e-5, lambda .1; motivée par dérive d'ancre des premiers résultats. Relecture audit après correction = réutilisation, pas nouvelle validation indépendante.

## Rejeu et tests

Depuis lang-fr :
```sh
python -m precision_lab.test_llm_jepa
python -m precision_lab.test_precision
bash tests/host/run.sh
python -m precision_lab.llm_jepa --master /chemin/INT3_SELECTED_master.npz --parent-header-sha256 b352185a2a820a18a225c0abff4bdcdfd0f42c669464182fdc58506445a9fbec --out /tmp/llm-jepa-run --steps 24 --seed 42
```
Le master FP32 expérimental se régénère par la recette G32 du rapport auto-quant précédent, ou utilise le checkpoint local exact. L'en-tête déployé public n'est pas le master FP32. Les deux premiers résultats précèdent l'ajout d'arguments CLI task-weight/lr/jepa-weight; leurs valeurs par défaut gardent la même formule. Aucun nouveau poids exporté. Quatre nouveaux tests (différences finies pour gradient symétrique, invariance du padding causal, validation erreurs, partition), sept tests existants, régression hôte C 26/26 et garde runtime. Le script JEPA autonome antérieur, qui enregistrait l'initialisation, n'est pas corrigé par cette nouvelle voie; correction propre ouverte.

## Résultats

| Essai | Bras | PPL ancre | Top-1 ancre | NLL réponse audit | Top-1 tokens audit | Retrieval audit | Cos audit | Garde dev/ancre |
|---|---|---:|---:|---:|---:|---:|---:|---|
| seed42 | parent | 27.6871 | 29.27 % | 6.6940 | 4.76 % | 12.50 % | 0.1413 | REF |
| seed42 | ce_kd | 30.7931 | 27.10 % | 2.1405 | 59.52 % | 12.50 % | 0.1700 | FALSE |
| seed42 | ce_kd_jepa | 31.1825 | 26.86 % | 2.2571 | 60.71 % | 20.83 % | 0.7172 | FALSE |
| seed43 | parent | 27.6871 | 29.27 % | 6.6940 | 4.76 % | 12.50 % | 0.1413 | REF |
| seed43 | ce_kd | 31.0797 | 26.15 % | 2.0410 | 59.52 % | 12.50 % | 0.2361 | FALSE |
| seed43 | ce_kd_jepa | 31.6915 | 27.44 % | 2.2062 | 59.52 % | 16.67 % | 0.7421 | FALSE |
| corrective_seed42 | parent | 27.6871 | 29.27 % | 6.6940 | 4.76 % | 12.50 % | 0.1413 | REF |
| corrective_seed42 | ce_kd | 28.1600 | 29.03 % | 4.0794 | 20.24 % | 12.50 % | 0.1775 | TRUE |
| corrective_seed42 | ce_kd_jepa | 28.2254 | 29.15 % | 4.1240 | 21.43 % | 12.50 % | 0.3371 | TRUE |

Décision : première vague refusée pour les deux bras, sur deux graines. Cosinus moyen audit .2031 vers .7296 et retrieval de 12.5 vers 18.75 %; aucune preuve statistique, 24 items réutilisés par graine et jeu minuscule. Perplexité ancre moyenne 30.94 contre 31.44; le parent était à 27.69. La correction passe les gardes prédéfinies pour les deux bras, mais ne montre pas de gain de retrieval (.125 = hasard uniforme) et dégrade légèrement NLL réponse par rapport à CE/KD seul. Top1 token audit 20.24 % contre 21.43 %, sans preuve d’un gain robuste. KL ancre .1562 et .1582 vs parent .1393. Aucun candidat n’est activé ni publié. Retenir la voie d’entraînement expérimentale et le contrôle de non-régression, pas les poids. Le réglage conservateur a été testé sur une seule graine après la première vague.

Suite proposée : séparer train/dev/audit par famille sémantique et formulations humaines, comparer variantes k=0 et k>0 sans modifier vocabulaire final, InfoNCE symétrique avec négatifs difficiles (inspiré VL-JEPA, pas identique), projection figée Q8 ou EMA comme ablations, mesurer marge positif/négatif, rang et classification par classes, calibrer lambda et poids replay sur dev uniquement, nouveau test verrouillé. SOUP : importer seulement données revues, paires distinctes de même intention, pas de faux corpus généré. D2 et SOSC : diagnostics spectraux et dynamique, pas de seuil universel. Le World Model capteurs→latent→SpykOrbe peut réserver la tête textuelle aux changements d’état utiles; VL-JEPA réel implique autre encodeur visuel et son coût ne disparaît pas. Aucune validation vision, P4/C6, 27B ou SOUP externe.
