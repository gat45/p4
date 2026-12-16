# LilyGO T-Display P4 TFT · État au 16 décembre 2026

**Décision de migration — suspendre le flash.** La dernière configuration matérielle vérifiée conserve Meck 0.7.1 en slot 0 et Orbe avec relais USB en slot 1. Le portage Muse natif s’est arrêté à la configuration CMake. Aucune image Muse autonome validée n’existe dans ce dossier.

| Question | Où vérifier |
|---|---|
| Qu’a réellement fait la carte ? | [Observations et limites](01-carte-et-firmwares.md) |
| Comment conserver le Wi-Fi de Meck ? | [Migration commune ESP-Hosted](02-migration-c6.md) |
| Pourquoi la 0.8.1 redémarre-t-elle ? | [Rapport anglais pour Meck](Meck-P4-watchdog-EN.md) |
| Quels forks ont été inspectés ? | [Résultats et périmètre](p4-results.md) et [références précises](sources.txt) |
| Quelles preuves peut-on rejouer ? | [Vérificateur hors ligne](verifier.py), [empreintes SHA-256](SHA256SUMS), [traces](logs/) |

## Lecture de l’archive

- Les [descripteurs des images](preuves/images.tsv) indiquent les versions internes et leurs positions dans les fichiers. Les [binaires](firmwares/) sont des pièces de comparaison. Plusieurs utilisent des partitions incompatibles entre elles. Une image fusionnée peut écraser le lanceur, des réglages et les deux slots. Aucun fichier ne doit être installé sur la seule foi de son nom.
- Les [scripts historiques](scripts/historique/) sont conservés comme texte, certains écrivaient sur la carte. Le numéro de série a été retiré. Les [scripts de portage](scripts/muse-native/) sont des brouillons archivés au moment de l’arrêt. Ils supposaient une arborescence de travail avec `orbe-tft` et `meck-orbe-tft` voisins, disponibles sous [firmware](../../firmware/). Le script de préparation Meck change les dépendances, il n’implémente pas le transport Wi-Fi.
- Le [relais USB](scripts/orbe-tft/bridge/) dépend d’un hôte Linux associé. Les sources opérationnelles de référence restent celles du [commit 2047601](https://github.com/gat45/p4/tree/2047601eeb1e3e5b71c12ffd6436862a595a6dce/firmware/orbe-tft).
- Les journaux sont des copies filtrées. Les identifiants matériels, les chemins personnels, les lignes sensibles et les octets illisibles sont masqués. Les originaux restent locaux. Les extraits de configuration ne contiennent que les valeurs utiles. Aucun dump de mémoire utilisateur, fichier de compte, enregistrement vocal ou jeton n’est joint.
- Les sorties de compilation, y compris les échecs intermédiaires, n’attestent pas à elles seules du fonctionnement physique. Les firmwares historiques absents du répertoire local ne sont pas reconstruits.

Pour contrôler l’archive hors ligne, lancer `python verifier.py` depuis ce dossier. Le script ne communique avec aucun appareil et ne modifie aucun fichier. Les empreintes prouvent l’intégrité des copies présentes. La traçabilité repose sur l’historique Git, les liens vers les sources et les journaux antérieurs.
