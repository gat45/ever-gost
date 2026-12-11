# Ever-Gost

Agent personnel de recherche avec mémoire locale, préférences vérifiables et recherches reprises après interruption.

**Version 0.3.3 — mémoire par projet, modèle local authentifié et outils MCP.** Le programme prépare une prédiction avec ses sources, peut la confier à un modèle local ou à un agent hôte, puis conserve la prédiction avant de recevoir la réponse humaine. Aucune fidélité à une personne réelle n'est établie.

## Démarrer

Python 3.10 ou plus récent. Le runtime utilise uniquement la bibliothèque standard. Depuis ce dépôt :

```bash
python -m evergost --help
python -m evergost --db private/demo.sqlite import examples/conversation.json
python -m evergost --db private/demo.sqlite observations
python -m evergost --db private/demo.sqlite review 1 --accept
python -m evergost --db private/demo.sqlite profile
python -m evergost --db private/demo.sqlite run "Préparer une recherche sourcée" --offline
```

L'exemple est synthétique. Les propositions restent inactives avant validation. Une préférence « pour cette réponse » garde une portée limitée à la conversation ; `stop` ne devient pas une préférence de style.

Installation facultative : `python -m pip install .`, puis commande `ever-gost`. La variable `EVERGOST_DB` remplace le chemin par défaut `~/.ever-gost.sqlite`. `--db` se place avant la sous-commande.

## Importer sa mémoire

```bash
python -m evergost --db private/me.sqlite import /chemin/conversations.json
python -m evergost --db private/me.sqlite import /chemin/messages.jsonl
python -m evergost --db private/me.sqlite import-markdown /chemin/clone-local-memellm
python -m evergost --db private/me.sqlite import-memellm /chemin/snapshot.json
python -m evergost --db private/me.sqlite import-bundle /chemin/memory-bundle.json
```

Formats : listes de messages, objets avec `messages`, JSONL, export ChatGPT avec `mapping` et `current_node`. Seule la branche active de l'export ChatGPT est retenue. Un export dont la branche est ambiguë doit être corrigé explicitement. Les pièces jointes binaires ne sont pas interprétées.

L'import memellm utilise un **clone local autorisé** ou un snapshot `schema: 1`. Il conserve chemins, sections, hashes et statuts de preuve. Le format snapshot correspond au runtime de la PR nº 2, encore non fusionnée lors de cette implémentation : https://github.com/gat45/memellm/pull/2. Aucune API HTTP memellm n'est supposée. Aucune conversation privée n'est fournie dans ce dépôt public.

L'[import de bundles](docs/MEMORY_BUNDLES.md) conserve une portée explicite pour
chaque enregistrement, sa provenance, son environnement, ses limites et ses
contradictions. Il distingue les citations utilisateur des synthèses importées.
Il n'accepte aucune préférence et ne confirme aucun objectif automatiquement.
Les imports Markdown et schema-1 historiques gardent leur portée globale.

Les anciens scripts et leurs tables sont conservés. Pour importer leurs données sans les valider automatiquement :

```bash
python -m evergost --db /chemin/ancienne.sqlite migrate-legacy
```

## Apprendre des retours d’expérience

Les corrections explicites peuvent désormais enregistrer une situation, une méthode,
un résultat et une leçon sourcée. Elles sont réutilisées dans le contexte des
recherches ultérieures, sans modifier les poids du modèle ni devenir des règles
universelles. Le formulaire de retour est également accessible depuis les recherches
locales enregistrées. Voir [le guide d’apprentissage](docs/LEARNING.md).

La recherche exploite également des vecteurs lexicaux locaux, des associations
et des méthodes explicitement partagées entre projets. Pour activer des embeddings
sémantiques, voir [le guide de mémoire associative](docs/ASSOCIATIVE_MEMORY.md).

Les recherches peuvent suivre deux tours de références publiques retrouvées dans
les sources initiales (option CLI `--iterate` ou case dans l’interface locale).
Voir [recherche itérative](docs/ITERATIVE_RESEARCH.md) pour les limites et la reprise.

Chaque recherche expose ses indicateurs de processus. Les évaluations humaines
sur l’objectif, les preuves, l’originalité et l’utilité restent distinctes des
verdicts du modèle. Voir [mesure de la progression](docs/PROGRESS.md).

## Vérifier et corriger le profil

```bash
python -m evergost --db private/me.sqlite observations --status proposed
python -m evergost --db private/me.sqlite review 1 --accept
python -m evergost --db private/me.sqlite review 2 --reject
python -m evergost --db private/me.sqlite profile --scope projet-exemple
```

Chaque proposition indique son message d'origine, son contexte, sa raison et sa portée. Rejeter une interprétation ne signifie pas confirmer son contraire. Une opposition explicitement confirmée peut désactiver une préférence antérieure dans le même contexte. Les imports répétés n'augmentent pas artificiellement le support.

L'extraction par défaut repose sur des marqueurs linguistiques. L'option `import --semantic` demande une analyse sémantique au modèle local et exige des extraits réellement présents dans les messages utilisateur. Elle ne confirme jamais les règles toute seule.

## Utiliser un modèle local

Le client utilise le protocole `/v1/chat/completions`, documenté par llama.cpp : https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md.

Avec un modèle GGUF déjà téléchargé et `llama-server` déjà installé :

```bash
llama-server -m /chemin/modele.gguf --host 127.0.0.1 --port 8080
python -m evergost --db private/me.sqlite run "Comparer mémoire et réflexion dans les agents" --source https://arxiv.org/abs/2304.03442
```

Options : `--base-url http://127.0.0.1:8080/v1`, `--model local`, `--timeout 30`, `--max-tokens 2048`. Variables : `EVERGOST_BASE_URL`, `EVERGOST_MODEL`. Le serveur doit supporter des réponses JSON. Les erreurs, sorties tronquées et réponses vides sont signalées ; aucune réponse de substitution n'est présentée comme celle du modèle.

`model-check` interroge `/v1/models` sans ouvrir la mémoire. L'option `--completion`
ajoute un bref appel de diagnostic sans données personnelles. `--model auto`
sélectionne uniquement un identifiant unique annoncé par le serveur. Une clé
peut être lue dans `EVERGOST_API_KEY` ou dans une variable explicitement nommée
avec `--api-key-env`. La clé n'est pas un argument de commande.

Un serveur sur une adresse IPv4 privée exige `--allow-private-network` pour
chaque lancement. Cette option concerne le client modèle ; l'interface web
Ever-Gost reste limitée à la machine locale. Voir les [commandes et limites
du branchement local](docs/LOCAL_MODEL.md).

Un endpoint HTTPS distant exige `--allow-remote-host` avec son nom DNS exact.
Le client conserve la vérification TLS et refuse les redirections ; cette
autorisation ne prouve pas la disponibilité du serveur ni le lieu du calcul.

Le programme prépare un plan, explore des alternatives, construit une réponse, la critique puis rend un verdict. Une révision supplémentaire est possible. Il garde des points de reprise en SQLite et limite chaque recherche à un budget d'appels. Ce sont des rôles successifs du même modèle, sans garantie d'indépendance entre leurs jugements.

```bash
python -m evergost --db private/me.sqlite run "agent memory" --discover --max-calls 7
python -m evergost --db private/me.sqlite runs
python -m evergost --db private/me.sqlite resume IDENTIFIANT --extra-calls 2
python -m evergost --db private/me.sqlite cancel IDENTIFIANT
```

`--discover` consulte les recherches arXiv, GitHub et Hugging Face. Les URLs directes de ces services, Reddit et ByHand sont aussi admises. La récupération est en lecture seule, limitée en taille et délai, sans authentification ni exécution d'outils sélectionnés par le modèle. Une source récupérée reste une source à vérifier. Une URL citée qui n'a pas été récupérée est refusée. Une source demandée inaccessible entraîne `REVISE`.

## Interface locale

```bash
python -m evergost --db private/me.sqlite serve --port 8787
```

Ouvrir l'URL affichée au lancement. L'interface permet de vérifier les propositions, consulter le profil, préparer une recherche, lire son résultat, la reprendre et l'arrêter. L'API est limitée à l'ordinateur local et protégée par une clé de session. Ce n'est pas une application Android native ni un service déployé à distance.

## Interroger l'agent sur une situation brute

```bash
python -m evergost --db private/me.sqlite react prepare private/situation.txt --context private/context.json --scope project:demo --output private/request.json
python -m evergost --db private/me.sqlite react predict private/situation.txt --scope project:demo --model local
python -m evergost --db private/me.sqlite mcp
```

`prepare` produit les messages et le schéma à fournir au modèle hôte, sans appeler de modèle. `predict` utilise le serveur local configuré. Le serveur MCP stdio expose six outils en lecture seule : profil, audit de profil, recherche mémoire, préparation, validation et prédiction. Il est lancé par un hôte compatible ; son installation dans ChatGPT n'est pas automatique.

Chaque contexte explicite porte une source et un statut. Un champ `scope` facultatif permet de limiter un souvenir à son projet ; seuls `global` et la portée demandée sont retenus. Le mode `--generic` exclut toute mémoire personnelle pour servir de comparaison.

Le protocole complet, les limites et les commandes de gel/évaluation sont dans [docs/REACTIONS.md](docs/REACTIONS.md). Les outils suivent MCP **2025-11-25** : https://modelcontextprotocol.io/specification/2025-11-25/basic/transports.

## Évaluer avant de parler de double numérique

```bash
python -m unittest discover -v
python -m evergost evaluate examples/evaluation.json examples/predictions.json
python -m evergost split examples/evaluation.json --train private/train.json --test private/test.json
```

Les exemples évaluent le logiciel. Une étude personnelle exige des décisions humaines annotées, conservées hors de l'apprentissage, et un modèle réel. Le découpage conserve les conversations entières et refuse les périodes qui se chevauchent. Les annotations attendues ne sont jamais transmises au prédicteur fourni à `evaluate_rules`.

`evaluate --generic fichier.json` compare les prédictions génériques et personnalisées. Métriques : accord exact, précision/rappel/F1, prédictions manquantes et Brier uniquement si les probabilités fournies permettent le calcul. `dpo-export paires.json sortie.jsonl` prépare des paires explicitement préférées ; cette commande n'entraîne aucun modèle.

## Données locales

```bash
python -m evergost --db private/me.sqlite backup /chemin/nouvelle-sauvegarde.sqlite
python -m evergost --db private/me.sqlite forget --conversation IDENTIFIANT
python -m evergost --db private/me.sqlite purge
```

Un oubli invalide les recherches enregistrées, car elles peuvent citer des éléments oubliés. `purge` efface les données locales des anciennes et nouvelles tables et compacte la base. Les sauvegardes et exports séparés restent à supprimer séparément. La base n'est pas chiffrée ; les permissions privées de fichier ne remplacent pas le chiffrement du disque. Sur Windows, les ACL du compte restent déterminantes.

Pour une conversation importée, `forget --conversation` retire aussi ses
observations et leurs revues. `forget --memory` retire le souvenir, ses
interprétations directement liées au même message et les checkpoints. Le message
original de la conversation, les citations indépendantes et les fichiers sources
restent présents ; utiliser l'oubli de conversation pour retirer la conversation
stockée. Les bundles n'ajoutent pas de préférences dérivées.

## État et limites

- Code et preuves : [docs/VALIDATION.md](docs/VALIDATION.md).
- Architecture et formats : [docs/architecture.md](docs/architecture.md).
- Feuille de route conservée : [ROADMAP.md](ROADMAP.md).
- Sources vérifiées : [docs/research.md](docs/research.md).

La recherche mémoire est lexicale. Pas de fidélité cognitive mesurée, d'entraînement LoRA, de graphe général, de veille planifiée, de portage ToRc/Hexagon/XDNA2, de voix ni de validation sur matériel utilisateur. Le modèle réel doit être installé séparément. Aucun choix de licence de distribution n'a été ajouté automatiquement au dépôt.

## Objectif global par projet (0.3.1)

Le rappel lexical ne doit jamais décider si l'objectif de fond apparaît dans le contexte. Un brief structuré, confirmé explicitement par l'utilisateur, conserve objectif, sous-objectifs, ressources, contraintes, inconnues et critères de réussite. Il est lié à une portée exacte `project:<id>` et injecté dans chaque étape de recherche et dans la prédiction personnalisée, même si les mots du rapport ne correspondent pas.

```bash
python -m evergost --db private/me.sqlite goal set examples/project-brief.json --scope project:search --source fixture:user-confirmation
python -m evergost --db private/me.sqlite goal show --scope project:search
python -m evergost --db private/me.sqlite run 'Review the report' --scope project:search --offline
python -m evergost --db private/me.sqlite react prepare report.txt --scope project:search
python -m evergost --db private/me.sqlite goal clear --scope project:search
```

Le fichier exemple est synthétique. Le setter est local et explicite, non disponible comme outil MCP d'écriture. La lecture MCP `evergost_prepare_reaction` inclut le brief lorsqu'il existe ; le mode générique ne le lit pas. Une nouvelle confirmation remplace le brief actif et les anciennes prédictions demeurent des archives indépendantes. Les runs figent la révision au départ ; une modification déclenche REVISE plutôt que de reprendre un ancien plan sous un autre objectif. L'effacement du brief supprime les checkpoints par prudence, mais pas les backups ni les fichiers externes déjà exportés. Les objectifs ne sont pas des autorisations, et citer leur preuve ne démontre ni l'alignement sémantique ni la fidélité personnelle. La sélection du projet et la confirmation du brief restent explicites. Aucun corpus personnel dans ce dépôt public.

Voir [les sources et le protocole d'évaluation](docs/GOAL_MEMORY_RESEARCH.md).

## Audit de profil et entretien (0.3.2)

```bash
python -m evergost --db private/me.sqlite interview --limit 3
python -m evergost --db private/me.sqlite interview-answer next_move 'Mon arbitrage explicite' --source local:user-answer
python -m evergost --db private/me.sqlite observations --status proposed
python -m evergost --db private/me.sqlite review 1 --accept
```

Douze dimensions de décision et de travail sont couvertes par des questions de situation. L'outil MCP read-only `evergost_profile_audit` peut proposer les prochaines questions. Un signal adjacent (ex. vérifier les preuves) ne résout pas une dimension différente (ex. arbitrer qualité/temps). Une réponse explicite reste proposée jusqu'à revue ; les questions en attente de revue ne sont pas répétées. Le nombre de dimensions documentées ne mesure pas une personnalité, une fidélité ou une confiance psychométrique. Les questions sont des gabarits déterministes, pas un LLM entraîné ; leur ordre est un choix de conception à évaluer. Aucun profil clinique ni donnée personnelle n'est fourni dans le dépôt public.

Sources : https://arxiv.org/abs/2510.12015 (elicitation par questions successives) ; https://arxiv.org/abs/2510.17132 (préférences latentes) ; https://arxiv.org/abs/2610.30485 (mémoire des préférences d'interaction et contexte). Les résultats de ces publications ne sont pas reproduits par cette version.

## Continuité du profil (0.3.3)

Le moteur de recherche reçoit désormais le texte et le contexte des réponses
d'entretien acceptées, en plus du nom de la règle et de sa provenance. Les
propositions, rejets et réponses limitées à un autre projet restent exclus du
profil actif. Les nouvelles fonctionnalités réutilisent le stockage, les
objectifs, les entretiens et les évaluations existants.

Un réimport qui change l'ordre, les dates des messages ou la source invalide
les interprétations dépendantes. Les citations distinguent conversation et
message ; un réimport identique conserve les revues existantes.

Voir [l'état de fonctionnement et les lacunes restantes](docs/READINESS.md).
