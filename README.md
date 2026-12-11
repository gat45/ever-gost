# Ever-Gost

Agent personnel de recherche avec mémoire locale, préférences vérifiables et recherches reprises après interruption.

**Version 0.2 — noyau fonctionnel testé sur données synthétiques.** Le programme ne possède encore aucune mesure de fidélité à une personne réelle. Il apprend des critères de travail confirmés, pas une identité ni une conscience.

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
```

Formats : listes de messages, objets avec `messages`, JSONL, export ChatGPT avec `mapping` et `current_node`. Seule la branche active de l'export ChatGPT est retenue. Un export dont la branche est ambiguë doit être corrigé explicitement. Les pièces jointes binaires ne sont pas interprétées.

L'import memellm utilise un **clone local autorisé** ou un snapshot `schema: 1`. Il conserve chemins, sections, hashes et statuts de preuve. Le format snapshot correspond au runtime de la PR nº 2, encore non fusionnée lors de cette implémentation : https://github.com/gat45/memellm/pull/2. Aucune API HTTP memellm n'est supposée. Aucune conversation privée n'est fournie dans ce dépôt public.

Les anciens scripts et leurs tables sont conservés. Pour importer leurs données sans les valider automatiquement :

```bash
python -m evergost --db /chemin/ancienne.sqlite migrate-legacy
```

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

## État et limites

- Code et preuves : [docs/VALIDATION.md](docs/VALIDATION.md).
- Architecture et formats : [docs/architecture.md](docs/architecture.md).
- Feuille de route conservée : [ROADMAP.md](ROADMAP.md).
- Sources vérifiées : [docs/research.md](docs/research.md).

La recherche mémoire est lexicale. Pas de fidélité cognitive mesurée, d'entraînement LoRA, de graphe général, de veille planifiée, de portage ToRc/Hexagon/XDNA2, de voix ni de validation sur matériel utilisateur. Le modèle réel doit être installé séparément. Aucun choix de licence de distribution n'a été ajouté automatiquement au dépôt.
