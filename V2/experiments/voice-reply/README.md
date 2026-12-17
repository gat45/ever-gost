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

[Journal des 57 contrôles du banc V8](RESULTS.txt). Le lancement avec Node, les modèles audio, l’ASR en conditions réelles et le TTS n’ont pas été testés lors de cette livraison.

## Prochain test qui tranche

1. Rejouer le même lot français inédit pour trois configurations : V2, V2 + nœud de répartie, puis ce même nœud + détecteur de fin de tour. Conserver ASR, TTS et matériel identiques.
2. Mélanger perches connues, formulations nouvelles, citations dans une vraie question, mauvaise transcription, reprise de parole, banal « oui » et sujets sérieux. Annoter la vraie fin du tour avant le test.
3. Mesurer fin du tour → premier son audible, compte des coupures et faux départs, réussite au bon endroit, silence quand il faut, et jugement à l’aveugle de l’utilisatrice. Aucune cible universelle de latence présumée.
4. Si le choix de fin de tour échoue en français, comparer Pipecat et LiveKit en observation sans changer la parole produite. Ne pas entraîner un modèle de personnalité avant d’isoler ce problème.

## Extension : reconnaître avant de répliquer

[Catchphrase (Sweed et Shahaf, 2021)](https://aclanthology.org/2021.acl-short.1/) détecte des références culturelles reformulées dans du texte. [CB-Whisper (2024)](https://aclanthology.org/2024.lrec-main.262/) montre l’intérêt d'un vocabulaire ciblé pour récupérer des noms en reconnaissance vocale, sur anglais et chinois, pas le français. [Nema et al., Interspeech 2026](https://www.isca-archive.org/interspeech_2026/nema26_interspeech.html) rapproche les noms transcrits par plusieurs vues, notamment phonétique et sémantique. Ces travaux inspirent les étapes ; aucun de leurs modèles n’est intégré ici.

- `public-catalog.json` : huit références publiques, sources et quelques amorces, sans données personnelles et sans copie de sketch. Une source identifie l’œuvre ou l’émission ; elle ne certifie pas chaque variante de prononciation ou de formulation.
- `public-preset.cjs` charge cet index avant le premier tour. Les titres et variantes identifiés orientent une réponse originale ; ils ne sont pas eux-mêmes des ordres de prononcer une citation. Les ressemblances par trigrammes sont des suggestions, jamais une preuve.
- Une réponse directe exige une perche et une réponse approuvées dans `cues` : alias explicites sourcés, aucune collision et alternatives ASR concordantes si disponibles. Le test d’URL vérifie une forme HTTPS, pas la fiabilité du site. La provenance reste à relire avant ajout.
- Pour élargir le fonds, chercher et sourcer hors de la boucle orale, valider explicitement les perches et réponses, puis reconstruire l’index. Aucune recherche réseau ni conservation de conversation à l’exécution.
- Ce banc ne raccorde pas encore ASR, TTS, recherche Web automatique, Pipecat ou LiveKit. Mesurer rappel des références, attribution erronée, faux déclenchements et délai réel sur des voix françaises réservées avant d'étendre l'index. Le gain de couverture et la latence ne sont pas estimés.

```sh
node V2/experiments/voice-reply/test.cjs
node V2/experiments/voice-reply/test-references.cjs
```

## Mode jeu explicite : enchaîner des perches

Le mode `play` est une indication explicite de l’appelant et n’est jamais détecté par le texte lui-même. Il court-circuite les limites d’humour spontané pour les perches distinctes déjà approuvées. Le mode normal et le mode de plaisanterie ordinaire gardent leurs limites. Une question reste normale, sauf si elle se termine par un unique point d’interrogation et correspond exactement à une perche sourcée déclarée `interrogative` dans le mode jeu. Le catalogue public reste un index de références, pas une liste de réponses approuvées.

`playback.cjs` invalide une réplique en attente quand la personne reprend la parole. L’instance peut ensuite traiter le tour suivant. Il appartient à l’intégration réelle d’annuler le son déjà en cours, indépendamment du jeton en attente. Aucun accès à l’audio ni à l’appel Dot.

Banc : trois perches synthétiques consécutives, faux points d’interrogation, contexte précédent sans rapport, doute ASR, vraie question, seconde lecture et interruption. Voir [le journal](RESULTS.txt).

```sh
node V2/experiments/voice-reply/test-play.cjs
```
