# Architecture neurosymbolique — SNN + MicroAgent

Date : 18 decembre 2026

## 1. Contexte

Le projet ORBE a volontairement commence par un prototype PC (Python, Linux/Windows)
avant de cibler l'ESP32. L'objectif est de valider la logique avant d'optimiser
l'empreinte materielle.

Deux approches complementaires ont emerge :

| Critere | Spyke Orbe / Micro-SNN | MicroAgent 0.9.4 |
|---|---|---|
| Approche | Neuronale et numerique | Symbolique, causale et agentique |
| Unite de traitement | Neurones, synapses, signaux | Faits, regles, actions, objectifs |
| Apprentissage | Adaptation de coefficients predictifs | Apprentissage de transitions, procedures, gardes contextuelles |
| Prediction signaux continus | Fonction centrale | Pas une specialite du noyau actuel |
| Raisonnement causal | Non demontre | Mecanismes implementes, qualification incomplete |
| Planification multietape | Non demontree | Implementee sur PC |
| Traitement des echecs | Comparaison d'erreurs predictives | Reobservation, replanification, abstention, journal d'effets |
| Memoire | Etats et coefficients compacts | Faits, experiences, preuves structurees |
| Tracabilite | Metriques neuronales et predictives | Plans, provenance, permissions, resultats |
| Langage principal | C/C++ sur microcontroleur | Python sur PC |
| Fonctionnement sans LLM | Oui pour le SNN | Oui pour le coeur agentique |
| Validation ESP32 | Versions et essais materiels existent | Portage non realise a ce stade |

## 2. Architecture hybride proposee

```
Capteurs et telemetrie
        |
   +----+----+
   |         |
   v         v
Micro-SNN   MicroAgent
(signaux,   (faits verifies,
 predictions) objectifs)
   |         |
   +----+----+
        |
   Adaptateur : hypotheses, score, fraicheur
        |
   MicroAgent (decision)
        |
   Planification, permissions, choix d'action
        |
   Pilotes materiels et actionneurs
        |
   Observation independante des effets
        |
   +----+----+
   |         |
   v         v
Memoire    MicroAgent
causale    (mise a jour)
```

## 3. Contrat entre les modules

### SNN -> MicroAgent
- Le SNN soumet des observations transformees, des predictions ou des indications de risque.
- Chaque message identifie : source, instant d'observation, horizon de prevision, unites, score de fiabilite.
- Le SNN ne donne aucune permission.

### MicroAgent -> SNN
- MicroAgent traite les informations SNN comme des hypotheses, pas comme des faits certains.
- Il decide : verifier, agir, attendre ou s'abstenir.
- MicroAgent ne modifie pas directement les poids du SNN sans protocole d'apprentissage et d'evaluation.

### Securite
- Un pilote defaillant, une prediction perimee ou une valeur non finie ne doit jamais provoquer une action non autorisee.
- Un budget de calcul distinct et borne protege les fonctions essentielles du microcontroleur.

## 4. Exemple : surveillance thermique

1. Capteur temperature + capteur ventilateur.
2. SNN apprend les tendances, signale une montee inhabituelle.
3. MicroAgent recoit le signal, verifie sa fraicheur, relit les capteurs.
4. Si conditions et permissions OK -> action corrective parmi les primitives declarees.
5. Mesure l'effet reel.
6. Si echec -> replanifie ou demande intervention.
7. Resultat alimente la memoire causale ; observations numeriques alimentent le predicteur.

## 5. Feuille de route commune

1. Stabiliser les references (versions, taches, scenarios reproductibles).
2. Isoler un MicroAgent Core embarquable (faits, objectifs, transitions, recherche, politique, verification, sans dependances PC).
3. Porter le noyau en C/C++ (limites d'allocation, adaptateurs materiels, stockage robuste).
4. Definir l'interface SNN-agent (format compact, erreurs, delais, provenance, gestion hypotheses obsoletes).
5. Comparer 3 configurations sur la meme carte : SNN seul, MicroAgent seul, hybride.
6. Evaluer et optimiser (RAM, PSRAM, flash, latence, energie, precision, reussite missions, faux declenchements, reprise).
7. Valider le benefice reel (retenir l'hybridation uniquement si gain reproductible).

## 6. Sources

- gat45/p4 — depot public (commit 5525a58)
- Orbe TFT — README, revision 1879c1c6
- Poids neuronaux exportes (model.h, cortex.h)
- Cortex SNN et predicteur (NLMS, RLS38)
- Export et quantification des poids
- MicroAgent_Audit_Originel_0.9.4.md
- MicroAgent_ToDo_0.9.4.md

## 7. Limites

- Le portage et l'architecture hybride sont des propositions, non des resultats valides.
- Aucune mesure comparative independante sur une meme carte.
- MicroAgent 0.9.4 est alpha PC, pas un firmware ESP32 valide.
- La collaboration reste a demontrer ; ce document est une proposition de travail.
