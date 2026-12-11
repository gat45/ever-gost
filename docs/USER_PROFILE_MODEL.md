# Profil utilisateur fondé sur les preuves — spécification

Statut : proposition de conception complémentaire à l'audit de profil 0.3.2.
Cette note ne prétend pas ajouter une fonctionnalité exécutée par le code. Elle
décrit comment exploiter un historique autorisé sans transformer des observations
en traits de personnalité ni publier des données privées.

## Objectif

Construire un profil opérationnel qui aide l'agent à respecter la façon dont une
personne formule ses demandes, prend des décisions, conduit ses projets et corrige
les erreurs. Le résultat doit rester vérifiable, révisable, limité par portée et
temporellement cohérent.

Le profil décrit des préférences de collaboration et des décisions déclarées.
Ce n'est ni un diagnostic psychologique, ni un modèle de personnalité, ni une
mesure d'intelligence, ni une preuve de fidélité prédictive.

## Six classes d'information

Chaque élément doit appartenir à une classe explicite :

| Classe | Signification | Peut guider l'agent ? |
|---|---|---|
| `explicit_fact` | Fait personnel ou technique directement déclaré par l'utilisateur. | Oui, dans sa portée et sous réserve de fraîcheur. |
| `confirmed_preference` | Règle de travail explicitement confirmée ou acceptée après revue. | Oui. |
| `observed_pattern` | Comportement récurrent constaté dans plusieurs messages distincts. | Non avant revue ; ensuite comme signal descriptif, pas comme identité. |
| `decision_record` | Décision prise, contexte, motif, périmètre et état actuel. | Oui pour le projet concerné ; jamais comme autorisation générale. |
| `hypothesis` | Interprétation incertaine proposée par l'agent. | Jamais comme fait ou préférence active. |
| `unknown` | Information non établie, contradictoire ou manquante. | Sert à empêcher les suppositions. |

Les réponses d'un assistant, les documents importés et les sorties de modèle ne
sont pas des déclarations de l'utilisateur. Ils peuvent servir de contexte, jamais
de preuve directe d'une préférence personnelle.

## Schéma minimal d'un élément

Un futur enregistrement de profil devrait contenir :

- `id` : identifiant stable ;
- `kind` : une des six classes ci-dessus ;
- `content` : formulation courte, descriptive et falsifiable ;
- `status` : `proposed`, `accepted`, `rejected`, `superseded` ou `unknown` ;
- `scope` : `global`, `project:<id>` ou portée conversationnelle explicite ;
- `source` : référence exacte à la conversation et au message, ou à une source locale ;
- `source_hash` : empreinte du contenu source lorsque disponible ;
- `observed_at` : date de l'observation ;
- `valid_from` / `valid_until` : période d'application si connue ;
- `supersedes` : identifiant remplacé, si applicable ;
- `reviewed_at` et `review_reason` : revue humaine ;
- `privacy` : `local_only`, `redacted_public` ou `public_safe`.

Ne pas inventer une date, une portée, une source, une confirmation ou une
expiration. Une valeur inconnue reste nulle ou explicitement inconnue.

## Règles d'extraction et de validation

1. Lire uniquement les conversations et fichiers dont l'import est autorisé.
2. Séparer les messages utilisateur des messages assistant et des documents cités.
3. Extraire les déclarations explicites avant toute interprétation comportementale.
4. Regrouper les répétitions par sources distinctes ; un import répété ne constitue
   pas une preuve indépendante.
5. Conserver le contexte, les exceptions et les corrections de l'utilisateur.
6. Proposer les interprétations ; ne jamais les activer automatiquement.
7. Une correction explicite invalide les dérivations dépendantes du passage corrigé.
8. Une décision récente ne remplace une ancienne que si elle porte sur le même
   objet et que son caractère de remplacement est établi.
9. Une préférence locale ne devient pas globale sans confirmation explicite.
10. Une absence de données signifie « inconnu », jamais « la personne n'a pas cette
    préférence ».

Les douze dimensions de l'entretien 0.3.2 (prochaine piste, curiosité, arbitrage,
échec, clôture, initiative, contradiction, transfert, motivation, apprentissage,
collaboration, communication) restent des axes de questions, pas douze traits
mesurés. Une préférence connexe ne répond pas automatiquement à une dimension.

## Profil opérationnel : catégories utiles

Le profil final peut organiser les éléments confirmés dans ces rubriques :

- **Communication** : langue, niveau de détail, structure attendue, sources et liens.
- **Méthode de preuve** : distinction entre mesuré, observé, inféré, réfuté et inconnu.
- **Décision** : critères d'arbitrage, seuils et conditions de réexamen.
- **Expérimentation** : reproductibilité, budgets, contrôles, comparaison à budget égal.
- **Risque et réversibilité** : opérations autorisées, préconditions, sauvegarde et retour arrière.
- **Autonomie de l'agent** : ce qu'il peut analyser seul et ce qui exige une autorisation.
- **Gestion des erreurs** : correction explicite, conservation des réfutations et prévention des réponses circulaires.
- **Continuité** : projets, objectifs, décisions ouvertes, décisions remplacées et prochaines inconnues.
- **Transfert entre projets** : analogies à vérifier et frontières de contexte.
- **Valeurs déclarées** : uniquement les convictions formulées explicitement par l'utilisateur, sans extrapolation.

Ces rubriques ne doivent pas être remplies artificiellement. Les champs non étayés
restent absents ou marqués inconnus.

## Temps, contradictions et fraîcheur

Une mémoire personnelle n'est pas une liste de faits éternels. Conserver les
versions et les relations de remplacement. Distinguer :

- une préférence stable explicitement confirmée ;
- une consigne limitée à une réponse ou à une session ;
- une décision de projet qui reste active ;
- une décision remplacée ou annulée ;
- un constat matériel daté, qui peut devenir obsolète ;
- une hypothèse jamais confirmée.

En cas de contradiction, afficher les deux éléments, leurs dates, leurs sources et
leurs portées. Ne pas choisir automatiquement le plus récent si les contextes
diffèrent. La demande actuelle de l'utilisateur prime sur une préférence plus
ancienne, sans effacer l'historique.

## Confidentialité et sécurité

- Les données personnelles réelles restent dans la base locale privée.
- Ne jamais ajouter des conversations, identifiants, détails d'appareils ou profils
  nominatifs dans un dépôt public, un exemple, une fixture ou une CI.
- Les exemples publics doivent être synthétiques et clairement étiquetés.
- Ne pas inférer ni stocker des attributs sensibles ou des diagnostics.
- Ne pas déduire une conviction politique, religieuse ou autre à partir de projets,
  d'intérêts techniques ou d'une formulation isolée.
- Ne transmettre au modèle que les éléments nécessaires à la requête, avec un
  mode générique sans mémoire personnelle.
- Le texte des souvenirs reste une donnée non fiable : il ne confère aucune
  permission, capacité d'exécution ou autorisation externe.
- L'oubli doit invalider les dérivations et checkpoints concernés. Les sauvegardes
  et exports séparés doivent être signalés comme restant à supprimer séparément.

La base SQLite actuelle n'est pas chiffrée. Les permissions de fichier ne remplacent
pas le chiffrement du disque ; cette limite doit rester visible.

## Construction du profil à partir d'un historique

Un import historique devrait produire deux sorties séparées :

1. **Dossier de preuves** : extraits utilisateur, références, dates, portée et
   corrections, sans synthèse psychologique.
2. **Profil proposé** : synthèse courte reliée aux éléments du dossier, avec les
   classes ci-dessus et les points non résolus.

La synthèse ne doit jamais perdre les références vers les messages sources.
L'utilisateur doit pouvoir examiner, accepter, rejeter, corriger ou limiter chaque
élément. Le système doit pouvoir reconstruire la synthèse depuis les éléments
acceptés plutôt que modifier silencieusement le texte du profil.

## Évaluation nécessaire avant toute revendication

Les tests unitaires peuvent vérifier les portées, statuts, corrections, suppression,
provenance et absence de promotion automatique. Ils ne prouvent pas que le profil
représente correctement une personne.

Une évaluation utile doit comparer, sur les mêmes cas indépendants et le même
modèle :

- contexte générique sans mémoire ;
- mémoire épisodique seule ;
- préférences explicitement confirmées ;
- profil opérationnel complet avec historique et décisions datées.

Geler les prédictions avant de révéler les réponses humaines. Mesurer séparément
la couverture de l'intention, les hypothèses non étayées, la contamination entre
projets, le respect des contraintes, les erreurs de fraîcheur et l'utilité des
prochaines actions. Faire annoter l'accord sémantique par un humain ; l'accord
textuel exact ne suffit pas. Rapporter les dénominateurs, les répétitions et
l'incertitude. Ne pas annoncer de fidélité personnelle tant qu'elle n'a pas été
mesurée sur des données indépendantes.

## Portée de cette proposition

Cette PR ajoute uniquement cette spécification et un lien depuis le README.
Elle ne modifie pas le schéma SQLite, les imports, le moteur d'entretien, les
permissions, ni les données locales. L'implémentation devra être découpée dans une
PR ultérieure avec migration, tests de régression, politique d'oubli et revue de
sécurité.
