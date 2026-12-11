# Fusion de mémoires avec provenance

`ever-gost import-bundle chemin/bundle.json` importe une collection de preuves
dans la base SQLite locale existante. Il conserve les portées par projet,
les sources, les dates inconnues, les divergences et les corrections explicites.
Il ne consulte pas GitHub et ne transmet aucun contenu à un modèle.

Les imports historiques `import-markdown` et `import-memellm` restent compatibles.
Ils donnent une portée globale à leurs souvenirs. Utiliser un bundle pour une
fusion qui doit préserver plusieurs projets.

## Format

Exemple entièrement synthétique :

```json
{
  "schema": "evergost.memory-bundle.v1",
  "bundle_id": "synthetic-project-notes",
  "records": [
    {
      "id": "device-capacity-v1",
      "subject": "fixture:device-memory",
      "content": "Le poste de démonstration a une capacité déclarée de 12 unités.",
      "source": "fixture:conversation-1/message-3",
      "scope": "project:demo",
      "status": "USER_OBSERVATION",
      "source_origin": "direct_user",
      "observed_at": null,
      "metadata": {
        "environment": {"device": "poste synthétique"},
        "limitations": ["Déclaration sans vérification matérielle"],
        "kind": "fact",
        "review_state": "evidence_only"
      },
      "supersedes": null,
      "conflicts_with": []
    }
  ]
}
```

Tous les champs de l'exemple sont obligatoires. `metadata` accepte les détails
de provenance et les champs historiques à conserver. Chaque enregistrement est
limité à 8 000 octets pour préserver aussi sa provenance dans une requête de
réaction, son texte à 6 000 octets, le fichier à 16 Mio et la
collection entrante à 10 000 enregistrements. Les données restent privées dans la
base ; les fixtures publiques doivent être synthétiques.

Les statuts acceptés sont `USER_OBSERVATION`, `REPRODUCED`, `CODE_CONFIRMED`,
`DOC_CONFIRMED`, `HYPOTHESIS`, `FALSIFIED`, `OPEN`, `ASSISTANT_SUMMARY`.
Les origines sont `direct_user`, `user_supplied_summary`, `memory_archive`,
`primary_code`, `primary_document`, `executed_test`, `assistant_inference`.
Le statut et l'origine sont distincts : une citation utilisateur retrouvée dans
une archive peut conserver `USER_OBSERVATION` avec `memory_archive`. Un compte
rendu d'une autre IA reste une source indirecte. Une étiquette n'est pas une
vérification indépendante ; l'import ne reproduit aucun benchmark.

## Règles de fusion

- La portée doit être explicite : `global`, `project:<id>` ou
  `conversation:<id>`. Le rappel combine le global et la portée demandée.
- L'identité repose sur `bundle_id` et `id`, indépendamment du chemin local.
  Réimporter le même contenu ne le duplique pas et ne renforce pas sa preuve.
- Un identifiant déjà importé est immuable. Une correction utilise un nouvel
  identifiant et `supersedes`, dans le même sujet et la même portée.
- Une correction ne peut être antidatée ni remplacer une preuve forte par une
  hypothèse. Les cycles et les références absentes sont refusés.
- Les anciens éléments corrigés restent archivés, hors du rappel actif. Les
  checkpoints de recherche sont invalidés lorsqu'un souvenir existant est archivé.
- `conflicts_with` conserve les variantes. La date la plus récente ne désigne
  pas automatiquement un gagnant. Une divergence de taille peut correspondre
  à deux périmètres différents ; il faut conserver leurs environnements.
- L'absence d'un ancien élément dans un nouvel import ne le supprime pas.
  Utiliser `forget` ou `purge` pour un oubli explicite. Réimporter son fichier
  source peut le réintroduire ; exports et sauvegardes restent séparés.
- Si un élément référencé a été oublié, un lien historique déjà enregistré
  peut rester sans cible. Cela ne restaure pas le contenu oublié et ne bloque
  pas l'ajout d'autres éléments. Un nouvel élément ne peut pas créer un tel lien.

La validation complète précède l'ajout. L'écriture du lot est transactionnelle.
Les métadonnées et le lien d'origine sont conservés dans le contenu JSON du
souvenir ; sa référence `bundle:...` fournit l'identité et l'empreinte locales.

## Profil et objectifs

L'import n'accepte **aucune préférence** et ne définit **aucun objectif confirmé**.
Une synthèse de profil peut être conservée avec `ASSISTANT_SUMMARY` et un état
proposé dans ses métadonnées. Elle reste une pièce du dossier, pas une règle
acceptée. Les commandes `observe`, `interview-answer`, `review` et `goal` gardent
leurs rôles distincts. Aucune instruction contenue dans un souvenir n'accorde
une permission d'action.

Ce mécanisme réutilise le stockage existant. Il n'implémente pas l'ensemble de la
spécification de profil proposée dans la PR nº 1, ni une synchronisation continue
de GitHub, ni un connecteur automatique entre les conversations ChatGPT.

## Contrôle après import

```bash
ever-gost --db private/memory.sqlite import-bundle private/bundle.json
ever-gost --db private/memory.sqlite recall "capacité" --scope project:demo
ever-gost --db private/memory.sqlite profile --scope project:demo
```

Les tests vérifient les portées, l'idempotence, l'atomicité, les corrections,
les divergences et l'absence de promotion en préférence. Ils ne mesurent pas la
fidélité aux réactions spontanées d'une personne.
