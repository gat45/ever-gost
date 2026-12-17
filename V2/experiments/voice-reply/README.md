# Ever-Gost V2 : répartie vocale, banc isolé

La décision doit arriver avant le premier son. Prototype indépendant, non chargé par la CLI V2, par Dot ou par un appareil. Exemples inventés, pas de transcription ni de corpus personnel.

## Ce qu’on reprend, et ce qu’on laisse

| Source | Apport | Limite |
|---|---|---|
| [TurnGPT (2020), résumé](https://aclanthology.org/2020.findings-emnlp.268/) | Évaluer si le tour est sémantiquement terminé, plutôt que compter uniquement le silence. | Prédiction de fin de tour, pas choix d'une réplique. |
| [VAP multilingue (2024), résumé](https://aclanthology.org/2024.lrec-main.1036/) | Écouter les indices audio aussi. Le transfert d’une langue à l’autre ne va pas de soi. | Anglais, mandarin et japonais dans l’étude, pas ce français. |
| [Pipecat Smart Turn v3, fiche modèle](https://huggingface.co/pipecat-ai/smart-turn-v3) | Candidat audio pour une comparaison locale, à côté du pipeline ASR/VAD. | Ni intégré ni mesuré ici. |
| [LiveKit Turn Detector, documentation](https://docs.livekit.io/agents/logic/turns/turn-detector/) et [eot-bench](https://github.com/livekit/eot-bench) | Candidat avec prise en charge documentée du français ; banc de fin de tour réutilisable comme méthode. | Les scores publics ne prédisent ni notre français familier ni le temps jusqu’au son joué. |
| [Kyutai Moshi, papier](https://kyutai.org/Moshi.pdf) et [code](https://github.com/kyutai-labs/moshi) | Référence pour écouter et générer en même temps. | Pas la première intégration : ne prouve ni la personnalité voulue ni une intégration légère dans V2. |
| [InCharacter (2024), résumé](https://aclanthology.org/2024.acl-long.102/) | Tester le comportement de la personnalité sur des situations nouvelles. | Une fidélité de personnage ne mesure pas ce que l’utilisatrice trouve drôle. |
| [Humour des LLM (2023), étude](https://aclanthology.org/2023.wassa-1.29/) | Contrôler répétition et diversité sur un lot réservé. | Résultats sur le modèle et les consignes de l’époque, pas score des modèles actuels. |
| [France Télévisions, Les Rois de la parodie](https://www.francetvpro.fr/contenu-de-presse/4811), [producteur](https://www.carson-groupe.com/page-les-rois-de-la-parodie/), [INA : Les Nuls en 1987](https://www.youtube.com/watch?v=0zA6apjwhqg), [Canal+ : Les Nuls](https://www.canalplus.com/canalplus-story/les-nuls/), [chaîne des Inconnus](https://www.youtube.com/channel/UCXY5L6p4n3COUBqaTJY-2tQ) | Annoter le faux sérieux, le changement de registre, le rappel et le silence après la chute. | Sources de références et de mise en scène, pas un corpus de transcriptions à republier. |
| [GitHub LiveKit #3427](https://github.com/livekit/agents/issues/3427), [Reddit : retour sur le VAD](https://www.reddit.com/r/LocalLLaMA/comments/1smzsff/vad_issues_takes_too_much_time_to_understand_when/) | Cas à rejouer : faux départ pendant une pause, réponse trop tardive. | Signalements d’utilisateurs, pas une mesure comparative ni un défaut du prototype. |

## Contrat testé

- Une instance par session, un identifiant croissant par tour. Un tour partiel ne produit aucun mot.
- La couche voix doit fournir `endConfirmed`, l’état de confiance ASR et `mode`. Le moteur ne les devine pas. En cas de doute, traitement normal.
- Une perche entière et explicite peut produire une réponse courte, sans préambule. Une perche inconnue en mode complice peut demander une improvisation d’une phrase. Le prototype ne génère pas cette phrase.
- En mode normal, jamais de vanne automatique. Une décision scellée ne se rejoue pas. Limite de fréquence et de répétition par session.
- Au raccordement réel, associer la lecture audio à l’identifiant du tour. Annuler la lecture devenue obsolète sur une reprise de parole. Le drapeau `interruptible` ne réalise pas cette annulation. Le `stop()` du banc ferme la session, il ne coupe aucun haut-parleur.

Exécuter depuis la racine :

```sh
node V2/experiments/voice-reply/test.cjs
```

[Journal des 23 contrôles du banc V8](RESULTS.txt). Le lancement avec Node, les modèles audio, l’ASR en conditions réelles et le TTS n’ont pas été testés lors de cette livraison.

## Prochain test qui tranche

1. Rejouer le même lot français inédit pour trois configurations : V2, V2 + nœud de répartie, puis ce même nœud + détecteur de fin de tour. Conserver ASR, TTS et matériel identiques.
2. Mélanger perches connues, formulations nouvelles, citations dans une vraie question, mauvaise transcription, reprise de parole, banal « oui » et sujets sérieux. Annoter la vraie fin du tour avant le test.
3. Mesurer fin du tour → premier son audible, compte des coupures et faux départs, réussite au bon endroit, silence quand il faut, et jugement à l’aveugle de l’utilisatrice. Aucune cible universelle de latence présumée.
4. Si le choix de fin de tour échoue en français, comparer Pipecat et LiveKit en observation sans changer la parole produite. Ne pas entraîner un modèle de personnalité avant d’isoler ce problème.
