# Réfutation des cinq claims P4 / D2 — 18 décembre 2026

## Périmètre et provenance
P4 base dfc30c47b8e23622f768cab3095b78a5e752f05a. D2-Bayesian-Geometry fd68c1f7a384bc3a81cf225e337a8f9760899bcf. D2-quant-planner 0fbf38cdf70cc9c2c1797e53ca32b8702181d8b6. L'audit privé précédent a déjà établi l'insuffisance du spectre pour prédire l'erreur quantifiée (matrices isospectrales, ratio maximum 1,715). Ce banc ajoute des contre-exemples dynamiques et une ablation entraînée. D2 spectral original, SOSC, et "D2" VICReg-like P4 sont des objets distincts. Aucune validation biologique ou modification du dépôt D2 original.

## D2 original : erreurs mathématiques / code
Sources exactes :
- https://github.com/gatman45/D2-Bayesian-Geometry/blob/fd68c1f7a384bc3a81cf225e337a8f9760899bcf/docs/D2_THEORY.md
- https://github.com/gatman45/D2-Bayesian-Geometry/blob/fd68c1f7a384bc3a81cf225e337a8f9760899bcf/simulations/build_bio_W.py
- https://github.com/gatman45/D2-Bayesian-Geometry/blob/fd68c1f7a384bc3a81cf225e337a8f9760899bcf/simulations/measure_alpha_w.py
- https://github.com/GaTmaNnes/d2-quant-planner/blob/0fbf38cdf70cc9c2c1797e53ca32b8702181d8b6/alpha_spectral_scanner.py

CODE_CONFIRMED : doc définit sigma_B comme lambda_max(WW^T) puis plus grande valeur singulière; première quantité est le carré de la seconde. Le générateur normalise la norme 2, pas rho(W). Rho(W) = max |lambda_i(W)| pour une matrice carrée. La pente de rang de log sigma n'est pas l'exposant de densité HT-SR sans hypothèses supplémentaires. Le clamp à 1 et le fallback à 2 masquent une métrique non définie. Le scanner D2-quant retourne 1.5 en exception et peut étiqueter INT8_SAFE sans mesure. Les seuils de qualité et de précision ne sont pas établis universellement. Référence Coppola et al. du document non vérifiée; ne pas en faire une preuve. Les valeurs 1.04 et 2.17 restent hypothèses contextuelles.

REPRODUCED : matrices A=diag(1.04,.2) et B=[[0,1.04],[.2,0]] mêmes valeurs singulières (1.04,.2), alpha historique 4.757023. Rho 1.04 vs .456070. Simulation tanh 64 pas, norme initiale 1.414e-6, finale 1.231e-5 vs 2.131e-28. A est localement instable à l'origine; B stable pour cette dynamique. Deux matrices nilpotentes C=[[0,1.04],[0,0]], D=C^T, chacune rho=0 mais rho(CD)=1.0816; alternance croissante. Aucun certificat de stabilité dynamique ne découle du seul spectre singulier, ni du rayon individuel si le système commute.
Théorème 2 D2 : log(sigma_i(cW))=log(c)+log(sigma_i(W)); pente inchangée sur le même ensemble retenu. Pour 16 graines × 6 gains .5,.8,1,1.04,1.2,2, N=128, la pente relative est constante par graine à 1e-10. Les sources exactes, fonctions isolées par AST, vérifient 96 cas (matrice 5.55e-16, alpha 9.77e-15 max). A norme 1.04, rho observé .466637–.578071; aucun caractère critique déduit. Le fallback absolu peut changer artificiellement alpha au changement d'échelle. Test de rang plat : pente 0 et R² non défini, ne pas forcer 1. Le diagnostic proposé retourne invalid pour zéro, non fini ou rang insuffisant; il conserve métriques séparées. Ce n'est pas un ajustement de densité ni une preuve de loi de puissance.

## D2 P4 : mécanisme différent
Contre-exemple Walsh-Hadamard : 384 lignes, 32 dimensions, six classes avec distribution identique, écart type .7, rang effectif 32, D2 floor .60 = 1.34e-36, MSE identité 0, classification maximale 1/6. Dispersion et exactitude de prédiction ne garantissent pas la sémantique. Effondrement exact : régularisation 6.962 mais gradient nul; la pénalité n'est pas une garantie d'évasion de ce point stationnaire.

## Ablation entraînée, aucune sélection sur diagnostic
Graines 50–52, même initialisation, mini-batches et 48 pas partagés (hors bras non entraîné), FP puis PTQ groupes32, vecteurs inchangés. Compare encodeur aléatoire, JEPA sans D2, JEPA avec .15×(D2 contexte + cible), floors .50/.60. Nous n'utilisons pas QAT ici, afin d'isoler le format sur le même checkpoint. 24 évaluations, 27 têtes, 576 exemples train ALGO, 384 dev, 989 textes éligibles du précédent audit figé, dont 288 dans les trois familles principales et 701 hors protocole; les longs ne sont pas éligibles. Ce diagnostic réutilise un audit déjà connu, pas un nouvel échantillon humain indépendant. 64 fenêtres par domaine (dev, récit synthétique, tokens aléatoires). Pour chaque bras la garde compare au point initial de même format. Retrieval mesure identité de fenêtre, non sémantique. Aucun modèle promu.

| Bras | bits | garde dev / récit / random (sur 3) | retrieval dev / récit / random % |
|---|---:|---|---|
| aléatoire | 2 | 0/0/0 | 9.90 / 2.60 / 10.94 |
| aléatoire | 3 | 0/0/0 | 14.06 / 4.17 / 10.94 |
| JEPA sans D2 | 2 | 0/0/0 | 14.06 / 5.21 / 17.71 |
| JEPA sans D2 | 3 | 0/0/0 | 30.21 / 6.77 / 17.19 |
| JEPA floor .50 | 2 | 3/2/2 | 42.71 / 4.69 / 31.25 |
| JEPA floor .50 | 3 | 3/0/2 | 78.65 / 6.25 / 64.06 |
| JEPA floor .60 | 2 | 3/3/3 | 39.58 / 3.65 / 34.90 |
| JEPA floor .60 | 3 | 2/1/1 | 80.21 / 9.38 / 65.62 |

Sans D2, MSE native dev INT3 .00150 contre .04572 (.50) et .06386 (.60) ; garde 0/3 et faible retrieval. La perte native seule est trompeuse. Sur checkpoint entraîné floor .60, gradient D2 pondéré / MSE = 1.19–1.82; cosinus -0.529 à -.204 sur minibatch fixe. Floor .50 ratio 1.10–1.95, cosinus -.498 à .007. Conflit local, pas preuve causale globale. La régularisation aide la dispersion/retrieval, ne garantit ni garde ni route. Sur récit, tous restent faibles.

| Route | connus % | paraphrases % | leurres % | faux acceptés OOD % |
|---|---:|---:|---:|---:|
| lexical seul |84.03|31.25|44.10|70.76|
| aléatoire + lexical 2 |84.72|23.96|42.36|8.84|
| aléatoire + lexical 3 |81.94|20.14|43.75|54.30|
| JEPA sans D2 + lexical 2 |86.81|32.29|43.75|73.37|
| JEPA sans D2 + lexical 3 |88.89|31.60|44.44|71.61|
| JEPA floor .50 + lexical 2 |78.12|18.75|40.28|46.22|
| JEPA floor .50 + lexical 3 |82.29|18.75|40.28|50.64|
| JEPA floor .60 + lexical 2 |78.47|23.26|42.71|22.68|
| JEPA floor .60 + lexical 3 |80.56|18.06|37.15|26.91|

Raw accuracy, moyenne pondérée des 3 graines; OOD après seuil dev seulement (precision >=98%, minimum64), seuil 1.01 = abstention complète. Le faible OOD de floor .60 et aléatoire 2 est confondu avec plusieurs abstentions totales; jamais appeler cela sécurité ou précision améliorée. Les courbes à seuils fixes sont archivées. JEPA sans D2 améliore modestement certains scores bruts mais échoue aux gardes. JEPA ne peut pas être promu sur cette base; mieux distinguer objectif sémantique, négatifs difficiles, évaluation exacte et couverture.

## Trois autres contre-exemples
- Même poids 32 coefficients, quantifieur réel. MSE poids ternaire .257555 vs INT3 .052245. Même entrée bornée : logit FP +.111135, ternaire +1.935949, INT3 -.121564. Le 3 bits réduit l'erreur L2 mais inverse une décision. Même checkpoint entraîné : floor .60 paraphrases 23.26% en 2 vs 18.06% en 3. Sélection sur Pareto coût/précision, mesurer sensibilité fonctionnelle et marges. Ne jamais promouvoir selon bitwidth seul.
- SOUP : deux têtes linéaires 75% chacune, moyenne 50% (erreurs disjointes à fortes marges). Contre-exemple mathématique, pas simulation de bassin partagé. Précédent audit réel combiné 83.92/24.32/41.64% (connus/paraphrases/leurres) contre SOUP uniforme 82.86/24.65/42.20%. Greedy 84.13/24.26/41.64%. Une amélioration n'est pas systématique. Sélection sur dev puis test inédit, conserver le meilleur parent, aucune fusion récurrente automatique.
- Confiance : mêmes logits erronés, mise à l'échelle 1,5,10,20 augmente softmax .3522, .9674, .999773, .9999999897 sans changer argmax. Aucun seuil seul ne donne autorisation. Le parseur C strict testé dans l'audit précédent 24011/24011 mais ne comprend aucun des textes naturels; ne pas confondre refus sûr et compréhension. Le réseau propose seulement; validation schéma, domaine, arguments, contraintes, capacités et consentement selon action.

## Littérature
https://arxiv.org/abs/1901.08276 (HT-SR, densité empirique; distinct de pente de rang)
https://arxiv.org/abs/0706.1062 (ajustement loi puissance et alternatives)
https://pubmed.ncbi.nlm.nih.gov/22885243/ (echo state property, limites du rayon spectral)
https://arxiv.org/abs/2105.04906 (VICReg, variance/covariance; pas preuve de sémantique)
https://arxiv.org/abs/2301.08243 (I-JEPA, image, masque et représentation)
https://arxiv.org/abs/2203.05482 (Model Soups, gains empiriques sous conditions)
https://arxiv.org/abs/2301.10092 (reproduction avec dégradations ResNet/EfficientNet)
https://arxiv.org/abs/1906.02530 (incertitude sous distribution décalée, calibration insuffisante)
https://arxiv.org/abs/2402.17764 (ternaire entraîné, pas le PTQ de ce banc).

## Suite, sans modifier la production
D2 spectral : retirer les garanties universelles, métrique valide/invalide, nombre de valeurs, seuil relatif, estimateur statistique documenté, comparer densité et rang séparément. Tester stabilité sur Jacobiennes de trajectoire, Lyapunov conditionnel, gain transitoire, switching, perturbations et matrice réelle de SpykOrbe. SOSC : dissocier gain, mémoire, transfer entropy et coût mesuré; aucun indicateur ne décide seul.
P4 : garde multi-domaines, seuils et objectifs distincts, évaluation par tâche et risque-couverture, baseline lexical + aléatoire + sans régularisation. Former négatifs et paraphrases indépendants, tester nouveaux textes réels. Rejeter automatique si garde ou contrôle de protocole échoue. Pour 27B/ALGO/FID, tester covariances activations et sensibilité capa de sortie, à budget réel égal; aucun gain calculé sur 27B ici. Suspendre apprentissage autonome non validé. Pas de flash, analyse hôte NumPy seulement; modèle minuscule; 3 graines, pas de test statistique probant. Aucune modification du comportement P4 en production. Révision théorique D2 originale à faire séparément.
