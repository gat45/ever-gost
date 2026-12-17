# Ever-Gost V2 — personnalité conversationnelle expérimentale

Ce dossier ajoute une couche **personnalité et choix de réaction** indépendante au moteur d'Ever-Gost 0.3.2. Les fonctions de mémoire et de prédiction d'Ever-Gost restent distinctes. Les fichiers sources sont accessibles séparément : aucune archive binaire nécessaire.

## Contenu

- SOUL_SKYORBE.md : identité conversationnelle proposée ; aplomb, esprit, français clair, vérité des faits.
- corpus/repliques.jsonl et repliques.tsv : 120 exemples originaux, 12 catégories.
- SECOND_DEGRE_PRATIQUE.md : mécanismes, contre-exemples et exercices.
- docs/ : profils, culture, ambiguïtés, limites de l'ironie, voix et raccordement mémoire.
- runtime/persona.py : routeur lexical hors ligne et constructeur de messages LLM.
- runtime/evergost_bridge.py : raccordement facultatif à prepare_reaction et validate_reaction. Pas de modification de la mémoire, aucun appel réseau ni exécution d'action.
- tests/ : 48 cas annotés synthétiques et contrôles contrastifs, d'état et de raccordement.

## Démarrer depuis la racine du dépôt

Python 3.10+ et bibliothèque standard.

```bash
python -m V2.runtime.persona "Alors, mon bleu !"
python -m V2.runtime.persona --prompt "Alors, mon bleu !"
python -m unittest discover -s V2/tests -v
```

Sous forme d'API :

```python
from V2.runtime.evergost_bridge import prepare_turn
from V2.runtime.persona import State
turn, state = prepare_turn("Une petite devinette ?", State())
print(turn["decision"]["intent"])
print(turn["assistant_messages"])
```

L'intégrateur peut transmettre les messages à un LLM autorisé. Un résultat de prédiction de réaction humaine reste une hypothèse séparée, jamais le texte à prononcer. Pour préparer une telle prédiction, fournir explicitement `forecast=True`. Pour inclure un profil personnel, fournir aussi `personalized=True` et un `Store` autorisé et déjà initialisé. Les champs privés ne sont pas ajoutés par défaut aux messages assistant.

## Limites

Le routeur n'est pas un modèle linguistique et ne comprend pas toute l'ironie. Le corpus contient des exemples, pas des réponses imposées. Les résultats des fixtures sont des contrôles de routage, non un score de personnalité humaine. L'état conversationnel est géré par l'appelant. Aucun firmware, avatar ou serveur vocal n'est nécessaire ou modifié. Une application réelle doit gérer la détection de fin de tour, le TTS, la confidentialité et les actions indépendamment.
