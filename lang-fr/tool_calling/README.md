# ORBE P4 — appels d'outils parallèles (banc hôte)

Base : `5525a580ed5d93cc145812517d596a9907330373` (ORBE LLM).
Le P4 possède un prototype de personnalité, un portage Transformer C et des gardes
de ressources. Le `main.c` actuel utilise des identifiants de tokens factices.
Aucun modèle embarqué n'a encore démontré la génération d'appels structurés.

Ce module Python ajoute un contrat de type function calling, avec deux workers
hôte, quatre appels maximum par lot et un instantané immuable des ressources.
Il ne dispatch que trois outils locaux en lecture seule : état mémoire/audio,
calcul de budget mémoire et état neuronal. Il ne lit pas le matériel.
Il refuse les commandes arbitraires, les noms inconnus, les arguments invalides,
les identifiants dupliqués et les lots hors budget avant toute exécution.

`run_turn(model, messages, snapshot)` accepte un adaptateur de modèle fourni
par l'appelant. Le premier tour reçoit les schémas `TOOLS` et peut demander des
appels en parallèle. Le second tour reçoit les messages outils dans l'ordre
initial et doit terminer sans nouvel appel. Aucun I/O, réseau ou shell n'est
accessible via ces outils. L'adaptateur lui-même est hors périmètre.

Format : [function calling](https://platform.openai.com/docs/guides/function-calling).
Les capacités varient selon le modèle ; la compatibilité n'est pas démontrée
avec le Transformer P4.

## Test

```sh
cd lang-fr/tool_calling
python -m unittest -v
```

9 tests hôte, incluant une barrière synchronisée qui exige deux threads
simultanés. Ils vérifient le contrat et le dispatch ; ils n'évaluent pas
les compétences d'un vrai LLM, le débit ni la latence P4.
Le firmware et ses partitions restent inchangés.

## Suite

Relier l'adaptateur au modèle choisi, mesurer la validité des appels générés
sur un corpus distinct. Ensuite seulement, porter la table autorisée et les
arguments bornés en C, relier les snapshots réels du firmware et tester les
contraintes mémoire/audio. Mesurer séquentiel contre parallèle sur matériel.
Aucun flash ni build ESP-IDF effectué dans cette PR.
