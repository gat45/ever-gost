# Réactions brutes, appel par un agent et évaluation

Version 0.3, 11 décembre 2026. Le moteur accepte un rapport tel qu'il a été fourni. Aucun indicateur manuel du type `wrong_target=true` n'est requis. La politique JSON historique reste un exemple de règles ; elle n'est pas le prédicteur.

## Chemin d'inférence

`prepare_reaction` rassemble la situation, les préférences explicitement validées et les souvenirs retrouvés dans la portée demandée. Des extraits supplémentaires peuvent être fournis avec leur provenance. Le modèle reçoit deux messages et un schéma JSON. Il produit une réponse probable, des objections, des prochaines actions, des pistes et des incertitudes. Il peut s'abstenir. Il n'exécute aucune de ces actions.

La sortie cite les identifiants des éléments fournis. Le validateur refuse les références absentes, les changements de requête et les sorties qui ne respectent pas le schéma. Cette vérification établit la structure et les références ; elle ne prouve ni la vérité des sources, ni la pertinence sémantique de la réponse, ni sa fidélité à l'utilisateur.

Les clés et les messages du protocole sont liés à la situation par SHA-256. Ces empreintes détectent les incohérences ; elles ne certifient pas l'origine d'un document fourni par l'appelant.

## Contextes et projets

Exemple synthétique de `private/context.json` :

```json
[
  {
    "id": "u1",
    "content": "Le test doit utiliser l'appareil du projet A.",
    "source": "synthetic:conversation-a#message-1",
    "status": "user_statement",
    "scope": "project:a"
  },
  {
    "id": "u2",
    "content": "Présente les sources des résultats.",
    "source": "synthetic:conversation-b#message-2",
    "status": "user_statement",
    "scope": "global"
  }
]
```

Pour une requête dans `project:b`, `u1` est exclu et `u2` est conservé. Sans `scope`, un contexte explicite reste global pour compatibilité. L'appelant doit donc indiquer la portée des détails propres à un projet. Le programme ne devine pas leur appartenance. Les souvenirs de la base utilisent leur portée existante.

Les conversations importées n'ont pas automatiquement une portée projet ni une date limite de récupération. Pour un test rétrospectif, utiliser un snapshot de mémoire qui exclut la réponse cible et tous les messages ultérieurs. Le filtrage par projet ne remplace pas cette séparation chronologique.

## Modèle local

```bash
python -m evergost --db private/me.sqlite react predict private/situation.txt --context private/context.json --scope project:a --model local --output private/prediction.json
```

Le modèle doit être disponible sur le serveur loopback configuré. Aucun poids n'est inclus. Sans modèle accessible, une erreur est renvoyée ; aucune sortie factice ne remplace l'inférence.

## Modèle de l'hôte, dont un agent séparé

```bash
python -m evergost --db private/me.sqlite react prepare private/situation.txt --context private/context.json --scope project:a --output private/request.json
```

L'hôte transmet **uniquement `messages`** au modèle choisi et garde sa réponse JSON brute dans `private/response.json`. Il ne lui fournit ni la réponse humaine attendue, ni la sortie d'un autre modèle. Il doit enregistrer le modèle réellement utilisé et les limites de son identification.

```bash
python -m evergost react validate private/request.json private/response.json --model-label host-model-identifier --output private/prediction.json
python -m evergost react freeze private/request.json private/prediction.json private/frozen.json --case-id case-001
python -m evergost react score private/frozen.json
```

Les fichiers de sortie doivent être nouveaux. La prédiction gelée conserve la requête exacte, sa provenance, le modèle déclaré et l'heure de gel. Tant que la réponse réelle manque, l'accord exact et l'accord sémantique restent `null`. Une abstention n'est pas comptée comme une réussite.

Lorsque la véritable réponse est révélée :

```bash
python -m evergost react actual private/frozen.json private/observed.json --reply private/actual.txt --source human:conversation-reference --observed-at 2026-12-11T18:00:00Z
python -m evergost react score private/observed.json
```

La date ci-dessus est illustrative : remplacer par l'heure réelle de révélation, postérieure au gel. La commande crée un nouveau document et conserve le gel d'origine. Une comparaison générique/personnalisée utilise le même `case-id`, le même texte de situation et la même réponse réelle. Ne pas compter à la fois un gel et sa version observée comme deux échantillons.

L'accord textuel conserve casse, ponctuation et orthographe ; seules les fins de ligne, la normalisation Unicode et les espaces extérieurs sont normalisés. Un accord sémantique exige une annotation humaine explicitement déclarée. Aucun juge LLM n'est automatiquement présenté comme un évaluateur humain. Les identités et dates déclarées ne sont pas certifiées par un tiers.

## MCP stdio

L'hôte lance le serveur comme un processus :

```bash
python -m evergost --db /chemin/absolu/private/me.sqlite mcp
```

| Outil | Fonction |
|---|---|
| `evergost_profile` | Lire les préférences validées |
| `evergost_recall` | Retrouver les souvenirs avec leur provenance |
| `evergost_prepare_reaction` | Préparer les messages du modèle depuis un texte brut |
| `evergost_validate_reaction` | Vérifier une réponse du modèle hôte |
| `evergost_predict_reaction` | Appeler le modèle local puis valider sa réponse |

Les trois premiers et la validation fonctionnent sans serveur LLM. Le canal est JSON-RPC, un message UTF-8 par ligne. Le serveur prend en charge `initialize`, `notifications/initialized`, `ping`, `tools/list` et `tools/call`. Les erreurs de protocole et d'outils ne deviennent pas des prédictions.

Version prise en charge : **2025-11-25**. Références primaires :

- https://modelcontextprotocol.io/specification/2025-11-25/basic/transports
- https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle
- https://modelcontextprotocol.io/specification/2025-11-25/server/tools

La protection de ce canal repose sur l'accès au processus local et à son fichier de base. Le serveur n'ouvre aucun port et ne constitue pas un connecteur ChatGPT distant. Le processus reste synchrone ; une inférence en cours dépend du délai d'expiration du client local. L'API Web existante conserve son authentification séparée.

## Interpréter les résultats

Les tests unitaires utilisent des données et des modèles simulés. Ils vérifient le logiciel. Un appel réel via un agent hôte vérifie que le chemin produit une réponse avec un modèle réel ; il n'établit pas l'accord avec une réponse humaine encore inconnue.

Les anciens résultats sur des indicateurs fournis manuellement, dont le 9/9 de la politique et le 2/8 exploratoire, ne sont pas une mesure de fidélité. Ils ne servent pas à chiffrer la qualité de ce prédicteur. Une étude valable exige plusieurs cas séparés de l'apprentissage, des prédictions conservées avant révélation et des évaluations explicites.
