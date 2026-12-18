# P4 — candidats quantifiés entraînés (expérimentaux)

Poids issus des deux expériences hôte documentées dans [le rapport](../../../../reports/2026-12-18-auto-quant/README.md).
Ils sont publiés séparément de la production. Le fichier `../transformer_q8.h` reste inchangé. Aucun candidat n'est activé automatiquement.

| Fichier | Payload embarqué (octets) | PPL audit | Top-1 audit |
|---|---:|---:|---:|
| int3_mixed_136k.h | 136500 | 34.9350 | 24.7222 % |
| int3_g32_145k.h | 144756 | 33.9417 | 25.3092 % |
| ternary_g32_104k.h | 104052 | 50.5735 | 20.5754 % |

Chaque en-tête exporte sa propre instance de modèle et ses échelles ; sélectionner une seule variante pour un build d'essai, jamais plusieurs dans la même unité de compilation. Les tailles de payload ne sont pas celles du fichier texte C ni une mesure de RAM totale. Le ternaire utilise deux bits physiques par coefficient. Tests de parité C/Python déjà réalisés sur ces fichiers exacts ; aucune mesure sur P4/C6 physique et aucune validation SOUP avec professeur externe.

Empreintes SHA-256 (fichiers C) :

```
b352185a2a820a18a225c0abff4bdcdfd0f42c669464182fdc58506445a9fbec  int3_g32_145k.h
9792beab00a068d40404e54ef45160ac388708e1c02efec75729465f872cd318  int3_mixed_136k.h
dfa0ef20cc116fa6012f395dab262a5cf40e9fe9686132f475bcd928a599c9a6  ternary_g32_104k.h
```

Pipeline de régénération et résultats sources : commit 8da6e1d5abf12be77b6ab23db69c110f614ad13c.
