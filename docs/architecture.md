# Architecture et contrats — 0.2

## Circuit principal

L'import normalise les messages et conserve leur provenance. L'analyse propose des règles, avec extraits et contexte. La confirmation enregistre une décision explicite. Le profil actif combine règles globales et règles du contexte demandé. Le moteur de recherche consulte ce profil et les souvenirs pertinents, récupère les sources demandées puis exécute ses étapes bornées. Chaque résultat de modèle est validé avant d'être sauvegardé.

| Module | Responsabilité |
|---|---|
| `memory.py` | Tables SQLite `eg_*`, provenance, révisions, scopes, oublis, sauvegardes. |
| `importers.py` | JSON/JSONL, branche ChatGPT active, Markdown et snapshot memellm. |
| `analysis.py` | Propositions heuristiques ou sémantiques ; distinction arrêt/préférence. |
| `llm.py` | Transport local, taille/délai, validation des réponses ; aucune exécution d'outils. |
| `sources.py` | Sources publiques autorisées, taille/hash/date et statut non vérifié. |
| `workflow.py` | Plan, alternatives, réponse, critique, révision éventuelle, verdict, reprise. |
| `evaluation.py` | Jeux séparés, prédictions, comparaison et export de préférences. |
| `legacy.py` | Import explicite des tables prototype en conservant les originaux. |
| `cli.py`, `service.py`, `ui.html` | Interface commande et interface Web locale. |

## Conversation normalisée

```json
{
  "id": "example-conversation",
  "title": "Example",
  "source": "local:authorized-export",
  "messages": [
    {"id": "m1", "role": "user", "content": "Verify the evidence", "created_at": "2026-01-01T10:00:00Z"}
  ]
}
```

Un message assistant peut être du contexte. Il ne devient pas un fait personnel ni une preuve de préférence utilisateur. Les changements de branche/contenu invalident les observations dérivées de l'ancien contexte.

## États de préférence

`proposed` signifie une interprétation à vérifier. `accepted` signifie que cette interprétation a été confirmée. `rejected` signifie que cette interprétation a été refusée. La polarité `oppose`, lorsqu'elle est confirmée, désactive une règle antérieure dans sa portée. Une portée locale prime sur `global`. Le compteur de version trace les changements, sans constituer un historique restaurable de toutes les versions du profil.

## États d'une recherche

- `planned` : préparation enregistrée, aucun calcul exécuté en mode hors ligne.
- `running` : une étape est en cours ; le compteur est incrémenté avant l'appel modèle.
- `waiting_model` : modèle absent, transport ou résultat invalide ; erreur conservée.
- `budget_exhausted` : reprise possible avec ajout explicite de budget, maximum 16 appels.
- `completed` : étapes terminées, verdict `ACCEPT` ; le verdict reste un jugement du modèle.
- `needs_review` : verdict `REVISE`, y compris si une source demandée est inaccessible.
- `cancelled` : pas de nouvelle étape ; une réponse déjà en vol peut arriver, puis est ignorée.

L'annulation est vérifiée entre les opérations et après les réponses. Elle n'interrompt pas instantanément un socket déjà en attente. Le délai configuré borne cette attente. Une recherche peut consulter un profil modifié entre deux étapes ; les versions utilisées sont enregistrées.

## API locale

`serve` écoute uniquement sur `127.0.0.1`. Les routes API demandent `Authorization: Bearer <clé-de-session>`. Aucun secret n'est stocké dans le dépôt. Les changements de profil demandent une requête locale authentifiée. L'interface utilise `textContent` pour afficher les contenus importés.

| Méthode | Route | Entrée |
|---|---|---|
| GET | `/api/status` | — |
| GET | `/api/profile?scope=global` | portée |
| GET | `/api/observations?status=proposed` | statut facultatif |
| GET | `/api/recall?q=...&scope=global` | recherche |
| GET | `/api/runs` ou `/api/runs?id=...` | identifiant facultatif |
| POST | `/api/review` | `id`, `accepted`, `scope` et `reason` facultatifs |
| POST | `/api/run` | `task`, `scope`, `sources`, `offline`, `max_calls` |
| POST | `/api/resume` | `id`, `extra_calls` |
| POST | `/api/cancel` | `id` |

## Données et autorité

Les sources récupérées et les souvenirs sont des données. Ils n'accordent aucun outil à un modèle. Les préférences concernent la façon de travailler ; elles ne donnent pas l'autorisation de publier, supprimer à distance ou contacter quelqu'un. Les actions disponibles au runtime sont la lecture de sources publiques et l'écriture de ses propres enregistrements locaux.

La base n'est pas chiffrée. L'oubli invalide l'historique des recherches pour supprimer les copies dérivées. Les sauvegardes/exports séparés restent sous le contrôle de leur propriétaire. La récupération lexicale et les règles heuristiques ont des limites sémantiques : les tests logiciels ne prouvent pas qu'une intention humaine a été comprise correctement.
