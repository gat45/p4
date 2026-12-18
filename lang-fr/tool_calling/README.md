# ORBE P4 — appels d'outils parallèles (banc hôte + portage C)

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
accessible via ces outils.

Format : [function calling](https://platform.openai.com/docs/guides/function-calling).
Les capacités varient selon le modèle ; la compatibilité n'est pas démontrée
avec le Transformer P4.

## Adaptateurs et CLI

`adapters.py` fournit deux adaptateurs réels :

- `openai_compatible(base_url, api_key, model)` : endpoint HTTP compatible
  OpenAI (Ollama, serveur local, API distante), avec timeout, validation stricte
  de la réponse et conversion des arguments en chaîne JSON.
- `LocalTransformersModel(model_name)` : modèle instruct local sur CPU
  (transformers), template chat avec outils si disponible (format natif
  `<tool_call>`), sinon prompt JSON strict.

`cli.py` exécute un tour complet (snapshot + message + modèle) :

```sh
cd lang-fr
python -m tool_calling.cli --provider local --model Qwen/Qwen2.5-0.5B-Instruct \
  --message "Combien de neurones sont actifs ?" --free-ram 2048 --ram-reserve 512 \
  --active-neurons 39 --total-neurons 100 --audio-active --json
python -m tool_calling.cli --provider openai --base-url http://127.0.0.1:11434/v1 \
  --model qwen2.5:0.5b --message "Quelle est la mémoire libre ?"
```

## Mesure hôte (18/12/2026)

`eval_local.py`, corpus français de 10 demandes (3 outils + hors outils),
Qwen/Qwen2.5-0.5B-Instruct, CPU, snapshot fixe :

- lots valides : **10/10** ; erreurs : 0 ;
- outil attendu : **7/10** (échecs : « mémoire libre » et « combien d'octets
  libres » choisissent `memory_fit` au lieu de `resource_status` ; « état des
  neurones » ne déclenche aucun appel) ;
- réponse finale en texte : **10/10**.

Le contrat et l'exécution sont testés avec un vrai modèle, mais un modèle de
0,5 B se trompe encore d'outil. Aucun gain P4 ni débit n'est mesuré.

## Firmware C

`firmware/orbe-llm/main/agent_tools.{h,c}` porte le registre en lecture seule :
validation complète du lot avant exécution, 4 appels max, identifiants uniques,
arguments bornés, aucune allocation ni I/O. Diagnostic optionnel dans `main.c`
via `-DORBE_AGENT_TOOLS=1`. Test hôte C : `tests/test_agent_tools_c.py`.

## Test

```sh
cd lang-fr/tool_calling
python -m unittest -v
```

16 tests : contrat, concurrence réelle (barrière à deux threads), validation
stricte, adaptateurs HTTP et parseur natif. Ils n'évaluent pas le débit ni la
latence P4. Le firmware et ses partitions ne sont pas flashés.

## Suite

Mesurer sur un corpus plus large et un modèle plus fort ; mesurer séquentiel
contre parallèle sur P4 réel avec les snapshots du firmware. Aucun flash ni
build ESP-IDF effectué.
