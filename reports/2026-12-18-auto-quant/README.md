# P4 — précision, SOUP et auto-entraînement (18 décembre 2026)

Base distante : `1ea3b6c12faf610a76179898d9f5413a0fdc88b8`. Expérimentation hôte, pas flash carte.

## Mesures reproduites

| Profil | Payload octets | PPL audit | Top-1 audit | KL/Q8 |
|---|---:|---:|---:|---:|
| Q8 | 340340 | 29.2858 | 27.6709 % | 0 |
| INT3 ancien | 136820 | 35.8701 | 24.7864 % | .197128 |
| mixte G64 PTQ | 136500 | 35.9096 | 24.3651 % | .180181 |
| mixte G64 QAT+KD | 136500 | 34.9350 | 24.7222 % | .151203 |
| INT3 G32 PTQ | 144756 | 35.2352 | 24.4159 % | .177113 |
| INT3 G32 QAT+KD | 144756 | 33.9417 | 25.3092 % | .141706 |
| ternaire ancien | 96116 | 85.6746 | 15.7415 % | 1.015445 |
| ternaire G32 PTQ | 104052 | 81.0126 | 16.1747 % | .956345 |
| ternaire G32 QAT+KD | 104052 | 50.5735 | 20.5754 % | .508013 |

Toutes les mesures utilisent le même audit 66 944 tokens. PPL basse = meilleure. Top-1 = exactitude du prochain token, pas exactitude fonctionnelle ou raisonnement. Payload comprend poids et échelles, pas code, état ou alignement de la cible. Ternaire stocké à 2 bits physiques. Q8 enseignant figé, non modifié. INT3 G32 : +5.8 % de payload contre l'ancien INT3, -5.38 % de PPL, +0.523 point de top-1. Ternaire : +8.25 % de payload, -40.97 % PPL, +4.83 points top-1. Le mixte économise 320 octets et améliore PPL/KL, mais perd 0.064 point top-1 contre INT3 ancien : pas une dominance.

Contrôle hors domaine : 32 lignes de dialogues synthétiques CATIE du dépôt (`lang-fr/data/dialogues_catie.json`, blob Git `e229a73c61797f38a2d925bbc60c1e6587b90225`), indices 0..2170 par pas de 70, 12 864 tokens. PPL Q8 141.64 ; INT3 ancien 151.87, G32 entraîné 149.14 ; ternaire ancien 215.87, G32 entraîné 173.94. Les dialogues ne participent pas à la sélection. Ce n'est pas une preuve de généralisation sur des données humaines inédites.

## Correction et méthode

Gradient LayerNorm : cache de l'entrée normalisée avant affine, pas de sa sortie affine. Différences finies avec gamma/beta perturbés : voir grad_before/after. Le runtime C accepte de nouvelles matrices à précision par tenseur et échelles FP16 par groupe. Les vecteurs restent Q8. Ancien Q8 compatible. Tests C/Python : 128/128 tokens par candidat dans les 2 expériences (512/512), 256 contrôles supplémentaires sur séquences aléatoires. Régression Q8 26/26, tests de bornes et 7 tests unitaires nouveaux. Aucun gain de vitesse ou énergie sur carte mesuré.

Calibration : erreur quadratique pour les échelles, contraste NLL + 0.25 KL par matrice, sélection gloutonne 2/3/4 bits avec budget. Ce proxy ne garantit pas optimum global. QAT : maîtres FP32 reconstruits depuis Q8 (pas checkpoint FP32 original), forward quantifié, gradient STE, Adam, clipping norme 1. Chaque tour oppose CE et CE+KD (50 % de distribution du professeur Q8), mêmes lots et nombre d'étapes. Moitié replay aléatoire, moitié fenêtres difficiles choisies sur train par KL. Garde dev : amélioration NLL > .001, top1 au plus -0.5 point, KL au plus +.03 ; ancre NLL au plus +.01 et top1 au plus -0.5 point. Refus des deux candidats = rollback et arrêt. Deux tours aux essais ; reprise optionnelle bornée à six tours cumulés et manifeste d'intégrité. Pas d'auto-déploiement.

Découpage stories 0:760 train ; 760:840 dev ; 840:900 ancre ; 900:1000 audit. Le parent avait appris 0:900 ; dev/ancre sont distincts des nouvelles mises à jour mais pas du parent. L'audit agrégé avait déjà servi auparavant. Seed 42 unique. Le second essai change le groupe et le nombre d'étapes ; le gain inter-essais n'isole pas causalement les deux facteurs. Les résultats longs précèdent uniquement l'ajout reprise/checkpoint et validation SOUP, testés ensuite unitairement. Les sorties ne constituent pas une validation complète de la reprise longue.

## Exécution

De `lang-fr/` avec Python et NumPy, compilateur C disponible :

```sh
python -m precision_lab.test_precision
python -m precision_lab.auto_train --out /tmp/p4-mixed --steps 16 --rounds 2 --budget 136820 --dialogues data/dialogues_catie.json
python -m precision_lab.auto_train --out /tmp/p4-g32 --steps 32 --rounds 2 --budget 150000 --fixed-profile G32_INT3 --dialogues data/dialogues_catie.json
```

Si le JSON de dialogues est absent de la copie de travail, omettre `--dialogues` (audit principal identique). La reprise nécessite profil identique, Q8 et tokenizer identiques : `--resume-dir /tmp/p4-g32` et dossier de sortie distinct. Les en-têtes expérimentaux sont générés localement, pas publiés sans autorisation explicite ; le fichier `transformer_q8.h` de production n'est pas remplacé.

## SOUP : intégration des exemples approuvés

SOUP = MakazhanAlpamys/Soup, génération de données (pas mélange de poids). Référence épinglée :
https://github.com/MakazhanAlpamys/Soup/blob/2705fe9fe936f18e70c959cd613a2a86da012556/docs/data.md

Générer sur un fournisseur local compatible, exporter JSONL Alpaca ou ChatML à une paire utilisateur/assistant. Exemple de commande documentée en amont :
```sh
soup data generate --prompt "Exemples courts de dialogue français" --count 30 --format alpaca --provider server --api-base http://localhost:11434/v1
```
Vérifier humainement les réponses, dédupliquer, réserver une séparation train/évaluation. Créer un manifeste JSON contenant `sha256`, `approved: true`, `reviewer`, `source`, `split: "train"`. Puis ajouter `--soup-data fichier.jsonl --soup-review revue.json` à la commande. Le programme contrôle digest, approbation déclarée, format, doublons, recouvrement textuel, contexte et taille ; le digest ne certifie pas la véracité. Les exemples externes apprennent uniquement les tokens de réponse, sans KD Q8 sur ces lignes et à cadence fixe (1/4 des étapes). Le CLI SOUP et un professeur externe n'ont pas tourné ici : intégration locale validée sur fixtures uniquement. Pas de génération autonome approuvée implicitement.

## Littérature et contingences

- Hinton et al., distillation (https://arxiv.org/abs/1503.02531) : distributions du professeur plutôt que seules étiquettes.
- GPTQ (https://arxiv.org/abs/2210.17323) et AWQ (https://arxiv.org/abs/2306.00978) : motivation pour sensibilité par groupe/tenseur. Ni GPTQ ni AWQ ne sont réimplémentés ici.
- LLM-QAT (https://arxiv.org/abs/2305.17888) : motivation de distillation quantifiée ; adaptation petite architecture, pas reproduction du papier.
- BitNet b1.58 (https://arxiv.org/abs/2402.17764) : entraînement ternaire natif à explorer ; ne pas assimiler à notre PTQ/QAT de checkpoint Q8.
- Self-Instruct (https://arxiv.org/abs/2212.10560) : sélection d'exemples synthétiques ; pas de garantie sans validation/contre-exemples.
- Model collapse (https://doi.org/10.1038/s41586-024-07566-y) : maintenir données réelles ancrées et éviter les cascades exclusivement synthétiques.

Suite : comparer plusieurs seeds, corpus réellement inédit, contrôle température/professeur externe, optimum sous budget par programmation dynamique avec réévaluation d'interactions, quantification sensible aux activations et Hessienne diagonale, corrections de faible rang hors inférence, partage de poids SSM/RNN vérifié par ablation. P4/C6 : mesurer PSRAM/flash, cycles, latence, énergie, stabilité, synchronisation ; ne pas supposer que le transfert au C6 accélère le décodeur. Aucune conclusion D2/SOSC/27B sans spécification et expérience propre au modèle. Verdict hôte accepté, système complet à réviser.
