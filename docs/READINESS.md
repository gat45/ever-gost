# État de fonctionnement et lacunes vérifiables

Revue du 11 décembre 2026. La version 0.3.3 poursuit le noyau existant : mémoire,
réactions, objectifs et entretiens. Elle ne constitue pas un nouvel agent créé
à côté de ces composants.

## Chemins vérifiés dans le logiciel

| Fonction | Preuve logicielle | Limite |
|---|---|---|
| Import par projet | Bundle transactionnel, identifiants immuables, contradictions et origine | Un statut déclaré ne reproduit pas une expérience |
| Rappel | Portée exacte et contexte global, provenance intacte | Recherche lexicale ; pas de garantie de pertinence sémantique |
| Profil | Réponses acceptées transmises avec leur texte et contexte | Propositions distinctes des règles confirmées |
| Continuité | Invalidation après réordre, changement de date ou de source ; citations distinctes | Pas de synchronisation automatique d'un dépôt distant |
| Oubli | Retrait des interprétations directement liées au souvenir ; checkpoints invalidés | Sources, messages originaux indépendants et exports ont leur propre cycle d'oubli |
| Connexion modèle | GET modèles, authentification, POST texte, erreurs bornées | Les tests HTTP utilisent un serveur synthétique |
| MCP | Six outils stdio lisibles par un hôte compatible | Pas d'installation automatique dans une session ChatGPT |
| Évaluation | Prédiction figée, réponse réelle et évaluation distinctes | Un hash ne prouve pas l'absence de fuite temporelle |

## P0 — obtenir une vraie génération du modèle sélectionné

Le premier blocage est l'accès réseau à l'endpoint réellement fourni. Une
adresse LAN n'est utilisable que depuis un hôte qui possède une route vers ce
réseau. Un succès de compilation ou de test local ne prouve pas cet accès.

La validation utile suit cet ordre :

1. Lire `/v1/models` avec la configuration d'authentification choisie.
2. Identifier le modèle et son routage déclaré. Une adresse d'API locale peut
   aussi relayer un fournisseur distant.
3. Envoyer un petit contrôle sans mémoire et observer une réponse complète.
4. Préparer une réaction sur un cas autorisé, appeler ce modèle et valider le
   JSON, l'identifiant de requête et les références aux preuves.
5. Mesurer la latence et la taille de contexte sur cette exécution précise.

`model-check --completion` ne réalise que les trois premières étapes. Il ne
teste pas la génération JSON de l'agent. Le client exige actuellement un objet
JSON en sortie de `complete_json`; il ne force pas de grammaire commune à tous
les moteurs. Un refus de schéma est un échec à traiter, pas une réponse à inventer.

## P1 — évaluer une réaction inédite

Les tests logiciels vérifient les contrats. Pour mesurer la fidélité, conserver
un cas inédit, les objectifs connus au moment du cas, la version de mémoire et
la configuration du modèle. Geler les prédictions générique et personnalisée
avant de recevoir la réponse réelle. Faire évaluer les intentions et les
prochaines pistes, pas uniquement la ressemblance du texte.

Le filtrage automatique du corpus à une date passée n'est pas implémenté.
La séparation par projet n'est pas une séparation chronologique. Les anciennes
réactions déjà connues, leurs corrections et les résumés ultérieurs doivent être
exclus d'une évaluation indépendante. Une correction peut améliorer la mémoire
sans constituer un nouvel échantillon de test.

## P1 — terminer la revue du profil opérationnel

Les réponses exactes, les interprétations proposées et les arbitrages inconnus
sont des données différentes. Une absence de préférence acceptée dans la base
ne démontre pas une absence de préférence chez la personne. Lire les archives
avant de poser à nouveau une question déjà traitée.

La spécification de la PR nº 1 propose un modèle plus complet : durées de
validité, historique de décisions, classes de confidentialité, contradictions
et reconstruction du profil. Le bundle conserve ces détails dans ses métadonnées
sans prétendre appliquer toute cette politique au runtime.

## P2 — améliorer l'exploitation quotidienne

- Sélection du projet et des sources : encore explicite. Une sélection automatique
  doit afficher ses motifs et être évaluée sur les collisions entre projets.
- Mémoire : rappel lexical et provenance ; pas d'index sémantique ni de graphe
  général parcouru automatiquement. Avant d'ajouter un moteur, mesurer les faits
  utiles manqués par le rappel existant.
- Exécution durable : processus local, arrêt/reprise des recherches, API locale
  et MCP. L'installation sur le PC choisi et son démarrage restent à effectuer.
- Actions externes : les outils MCP exposés sont en lecture seule. La recherche
  récupère des sources bornées ; elle ne possède pas un exécuteur général de
  commandes. Ajouter de telles actions exige des permissions et des tests propres.
- Suivi des sources : un import n'est pas une synchronisation continue de GitHub
  et ne révèle pas les modifications ultérieures sans nouveau contrôle.

## Critères de disponibilité

**Noyau testé** : tests logiciels réussis sur le commit livré.

**Agent connecté** : une vraie requête atteint l'endpoint, le modèle est identifié
et une réponse de l'agent valide est archivée avec sa configuration.

**Mémoire utilisable** : import et rappel vérifiés dans la base réellement utilisée
par le processus qui appelle le modèle.

**Fidélité mesurée** : plusieurs cas indépendants, prédictions gelées et évaluations
humaines, avec dénominateurs et limites. Aucun nombre de tests unitaires ne remplit
ce dernier critère.
