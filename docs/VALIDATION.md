# Vérification de la version 0.2

Date : 11 décembre 2026, Europe/Paris. Base distante avant modification : `b4815b42734e88412c5a7734aec083db48664775`.

## Résultat logiciel

Commande réellement exécutée depuis la racine du dépôt :

```bash
python -m unittest discover
```

Résultat local : **127 tests, zéro échec**, Python 3.12.16, Linux. Les tests utilisent uniquement des données synthétiques, des bases temporaires et des serveurs HTTP locaux de simulation.

| Suite | Tests | Risque vérifié |
|---|---:|---|
| Baseline historique | 4 | Compatibilité des premières API |
| Analyse | 16 | Négations, contexte, citations, rôles, arrêt, preuve sémantique |
| Client modèle | 13 | Vrai protocole HTTP local, erreurs, tailles, délais, proxy, redirections |
| Mémoire | 19 | Persistance, scopes, révisions, déduplication, oublis, sauvegarde/purge |
| Imports | 18 | Branche ChatGPT, Markdown, formats memellm et supersession |
| Scripts historiques | 10 | Filtre policy, doublons, validation et compatibilité |
| Migration historique | 2 | Import explicite sans promotion automatique ni perte des originaux |
| Workflow | 12 | Reprise, budget, critique, annulation en vol, sources et citations |
| Sources | 9 | URLs, types, redirections, limites, extraction HTML et provenance |
| Évaluation | 11 | Séparation chronologique, fuite d'annotations, métriques, export DPO |
| CLI | 8 | Parcours complets entre processus et interdiction de réseau en mode hors ligne |
| Service/API | 5 | Authentification, origines, profil, recherche et arrêt par HTTP |

La revue indépendante a trouvé puis fait corriger une annulation écrasée après une récupération de source, une portée temporaire promue à globale, des observations conservées après modification de contexte, et une erreur d'authentification sur un en-tête malformé. Ces chemins possèdent des tests de régression.

La première matrice CI a aussi détecté une différence de diagnostic entre Python 3.10 et 3.12 pour une date compacte invalide. La validation du format `YYYY-MM-DD` a été rendue explicite avant l'appel à la bibliothèque standard. Run initial conservé : https://github.com/gat45/ever-gost/actions/runs/48822655632.

Sous Windows, le test de purge conservait une connexion SQLite de préparation ouverte. Le test ferme désormais explicitement cette connexion ; le gestionnaire de transaction SQLite ne ferme pas la connexion à lui seul. Le contrôle de permissions POSIX est ignoré sur Windows par conception.

## Parcours de bout en bout

`tests/test_service.py` lance deux vrais serveurs HTTP loopback : l'API Ever-Gost et un modèle simulé. Le test confirme une proposition, vérifie le profil transmis au modèle, exécute cinq étapes et relit le résultat sauvegardé. Cela prouve le raccordement des composants, **pas** la qualité des sorties d'un LLM.

`tests/test_cli.py` ouvre un processus Python neuf à chaque commande. Les scénarios couvrent import, confirmation, redémarrage, recherche hors ligne, oubli, sauvegarde et purge. Une garde sur les sockets détecte les tentatives réseau non attendues.

## Distribution et CI

```bash
python -m pip wheel --no-build-isolation --no-deps . --wheel-dir /chemin/temporaire
python -m pip install --no-deps --target /chemin/installation-temporaire /chemin/ever_gost-0.2.0-py3-none-any.whl
```

Construction locale de la wheel et installation isolée vérifiées. Le workflow GitHub configure Ubuntu et Windows, Python 3.10 et 3.12, tests puis installation du paquet. Le résultat exact de la CI se consulte sur le commit publié : https://github.com/gat45/ever-gost/actions.

## Ce qui n'a pas été mesuré

- Aucun modèle réel chargé et aucune conversation personnelle utilisée dans ces tests.
- Aucun taux de fidélité cognitive, d'anticipation ou d'imitation humaine établi.
- Aucun benchmark sur RTX 3060, OnePlus/Hexagon, XDNA2 ou Orange Pi.
- Aucun entraînement LoRA/DPO ; l'export de préférences est distinct de l'entraînement.
- Aucune qualification de disponibilité des services externes : leurs réponses sont simulées dans les tests de connecteurs.
- Aucune garantie générale contre les hallucinations ou les injections du modèle.
- Pas de chiffrement de base, d'application Android native ni de planification de veille permanente.

Les mesures réelles suivantes devront utiliser un modèle identifié, des décisions tenues hors apprentissage et le matériel cible explicitement indiqué. Les critères logiciels ne remplacent pas cette évaluation.

## Ajout 0.3 — réactions et MCP, 11 décembre 2026

Commande réellement exécutée : `python -m unittest discover`.

Résultat Linux/Python 3.12 : **186 tests, zéro échec**, dont 59 nouveaux tests : 24 pour la préparation/validation des réactions, 15 pour MCP, 18 pour le gel et l'évaluation, 2 pour les commandes entre processus. Ces tests restent synthétiques. La CI du commit publié donne séparément les résultats Windows et Python 3.10.

Un client en sous-processus a également utilisé le vrai canal MCP stdio pour préparer deux requêtes sur le même rapport privé : une générique et une personnalisée. Deux agents hôtes distincts, sans historique de la conversation parente, ont produit des réponses JSON avec un modèle réel. Le canal MCP a validé leurs structures et leurs références ; les deux prédictions ont été figées avant révélation de la réponse humaine. L'identifiant exact du modèle hôte n'est pas exposé par cet environnement : cette limite est enregistrée, aucun benchmark de modèle déterminé n'est revendiqué.

Le premier pilote a révélé un défaut : une information matérielle d'un autre projet, fournie sans portée, a contaminé la réponse personnalisée. La sortie initiale est conservée. Le champ facultatif `context.scope` filtre désormais les contextes selon le projet demandé ; un test de régression vérifie cette exclusion. Un nouvel appel du modèle après correction constitue un **retest de développement**, pas un échantillon indépendant pour calculer un progrès de fidélité.

La vraie réaction à ce rapport n'a pas encore été fournie. Le cas reste en attente, sans accord exact ni score sémantique. Les résultats personnels et leurs sources restent hors du dépôt public. L'existence du canal MCP local ne prouve pas qu'un connecteur distant soit installé dans ChatGPT.
