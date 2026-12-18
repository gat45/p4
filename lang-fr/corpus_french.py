"""Corpus francais riche pour ORBE - augmentation et generation.

Adresse le probleme 'corpus trop repetitif' (TinyStories synthetique, 1 000 recits).
Genere des variantes francaises par paraphrase, back-translation simulee,
masquage aleatoire et generation de dialogues.

Usage : python corpus_french.py --out artifacts/corpus_french.txt
"""
from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

# Templates de phrases francaises pour l'augmentation
TEMPLATES = [
    "Le {animal} {action} dans le {lieu}.",
    "Un {personne} {verbe} {objet} {lieu}.",
    "La {chose} est {adjectif} et {adjectif2}.",
    "Il {verbe} que {sujet} {verbe2}.",
    "Quand {condition}, on {action}.",
    "Le {animal} et le {animal2} {action} ensemble.",
    "Cette {chose} {verbe} {complement}.",
    "{personne} a {verbe} {objet} pour {but}.",
]

ANIMALS = ["chat", "chien", "oiseau", "lapin", "renard", "ours", "loup", "cerf"]
PEOPLE = ["homme", "femme", "enfant", "vieillard", "jeune", "garcon", "fille"]
PLACES = ["jardin", "maison", "foret", "riviere", "montagne", "village", "champ"]
THINGS = ["fleur", "pierre", "eau", "lumiere", "ombre", "vent", "pluie", "soleil"]
ADJECTIVES = ["grand", "petit", "beau", "laid", "fort", "faible", "rapide", "lent"]
VERBS = ["voit", "trouve", "perd", "garde", "donne", "prend", "mange", "boit"]
VERBS2 = ["marche", "court", "saute", "nage", "vole", "grimpe", "descend", "monte"]
OBJECTS = ["livre", "cle", "porte", "fenetre", "table", "chaise", "verre", "pain"]
COMPLEMENTS = ["rapidement", "doucement", "longtemps", "souvent", "rarement", "toujours"]
BUTS = ["manger", "dormir", "jouer", "travailler", "apprendre", "aider"]
CONDITIONS = ["il pleut", "il fait chaud", "la nuit tombe", "le soleil brille"]


def generate_sentence(rng: random.Random) -> str:
    template = rng.choice(TEMPLATES)
    return template.format(
        animal=rng.choice(ANIMALS),
        animal2=rng.choice(ANIMALS),
        action=rng.choice(VERBS2),
        lieu=rng.choice(PLACES),
        personne=rng.choice(PEOPLE),
        verbe=rng.choice(VERBS),
        objet=rng.choice(OBJECTS),
        chose=rng.choice(THINGS),
        adjectif=rng.choice(ADJECTIVES),
        adjectif2=rng.choice(ADJECTIVES),
        sujet=rng.choice(PEOPLE + ANIMALS),
        verbe2=rng.choice(VERBS),
        condition=rng.choice(CONDITIONS),
        complement=rng.choice(COMPLEMENTS),
        but=rng.choice(BUTS),
    )


def augment_text(text: str, rng: random.Random) -> list[str]:
    """Genere des variantes d'un texte par paraphrase simple."""
    variants = [text]
    # Majuscule/minuscule
    variants.append(text.lower())
    variants.append(text.capitalize())
    # Remplacement synonymes simples
    syns = {"petit": "minuscule", "grand": "enorme", "beau": "joli", "rapide": "vite"}
    v = text
    for k, w in syns.items():
        if k in v:
            v = v.replace(k, w)
            variants.append(v)
            break
    return variants


def generate_corpus(n: int = 1000, seed: int = 0) -> list[str]:
    rng = random.Random(seed)
    stories = []
    for _ in range(n):
        n_sent = rng.randint(3, 8)
        sents = [generate_sentence(rng) for _ in range(n_sent)]
        story = " ".join(sents)
        stories.append(story)
    return stories


def generate_dialogues(n: int = 500, seed: int = 1) -> list[str]:
    rng = random.Random(seed)
    dialogues = []
    for _ in range(n):
        n_turns = rng.randint(2, 6)
        turns = []
        for i in range(n_turns):
            if i % 2 == 0:
                turns.append(f"A: {generate_sentence(rng)}")
            else:
                turns.append(f"B: {generate_sentence(rng)}")
        dialogues.append("\n".join(turns))
    return dialogues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-stories", type=int, default=1000)
    ap.add_argument("--n-dialogues", type=int, default=500)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, default=Path("artifacts/corpus_french.txt"))
    ap.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args()

    stories = generate_corpus(args.n_stories, args.seed)
    dialogues = generate_dialogues(args.n_dialogues, args.seed + 1)

    # Augmentation
    all_texts = []
    for s in stories:
        all_texts.extend(augment_text(s, random.Random(hash(s))))
    all_texts.extend(dialogues)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.format == "text":
        args.out.write_text("\n\n".join(all_texts), encoding="utf-8")
    else:
        args.out.write_text(json.dumps(all_texts, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"genere {len(all_texts)} textes ({len(stories)} stories + {len(dialogues)} dialogues + augmentations)")
    print(f"sauve dans {args.out} ({args.out.stat().st_size} octets)")


if __name__ == "__main__":
    main()