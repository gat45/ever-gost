# Fondations vérifiées et implications d'implémentation

Consultation : 11 décembre 2026. Les publications guident la conception ; elles ne constituent pas une mesure d'Ever-Gost.

| Source primaire | Choix concret | Limite |
|---|---|---|
| https://arxiv.org/abs/2304.03442 | Séparer observation, récupération, réflexion et planification. | Le caractère plausible d'agents simulés ne prouve pas la fidélité à une personne. |
| https://arxiv.org/abs/2310.08560 | Stocker l'historique hors de la fenêtre du modèle et récupérer le contexte utile. | Ever-Gost utilise actuellement une récupération lexicale simple, sans réimplémenter MemGPT. |
| https://arxiv.org/abs/2411.10109 | Réserver des réponses humaines hors apprentissage et comparer à la stabilité des réponses humaines. | Le papier a plusieurs versions ; aucun pourcentage publié n'est transposé à Ever-Gost. |
| https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md | Client local `/v1/chat/completions`, réponse JSON et erreurs vérifiées. | Un serveur HTTP simulé valide le protocole, pas la qualité d'un modèle ou un backend matériel. |
| https://huggingface.co/docs/trl/dpo_trainer | Préparer des données `prompt`, `chosen`, `rejected` avec provenance. | L'export est implémenté ; l'entraînement DPO/LoRA ne l'est pas. |
| https://www.byhand.ai/about | Ressources complémentaires pour comprendre RAG, outils et entraînement. | Ressource pédagogique, pas preuve expérimentale de fidélité personnelle. |

## Hypothèses à tester

1. Une mémoire de décisions confirmées améliore l'accord sur des demandes futures, comparée au même modèle sans personnalisation.
2. Des préférences propres à chaque contexte limitent les erreurs dues à la généralisation d'une correction ponctuelle.
3. La critique et la révision améliorent la qualité des sources ; un jugement supplémentaire du même modèle n'est toutefois pas un vérificateur indépendant.
4. Les retours négatifs réduisent les erreurs répétées sans supprimer les préférences pertinentes dans d'autres projets.

Comparer au minimum modèle générique, récupération seule et récupération avec préférences confirmées. Geler les données d'apprentissage avant le test. Conserver des conversations entières du même côté du découpage. Mesurer accord, erreurs répétées, qualité de preuve et coût. Publier les nombres de cas et les échecs, sans score global de « conscience ».

## Contrat memellm

Source : https://github.com/gat45/memellm et https://github.com/gat45/memellm/pull/2. Au moment de la vérification, `main` contient principalement le corpus documentaire. La PR nº 2 ajoute un runtime distinct non fusionné, avec MCP stdio et snapshots schema 1. Ever-Gost importe un clone Markdown local ou ce format de snapshot. Aucun code ni corpus privé n'a été recopié dans le dépôt public.

Les références non vérifiées annoncées dans des conversations antérieures ne sont pas des dépendances de cette implémentation.

