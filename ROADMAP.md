# Feuille de route Ever-Gost

Mise à jour : 11 décembre 2026. **Codé**, **testé avec fixtures** et **validé sur données/matériel réels** sont des états distincts. Aucune case ci-dessous ne certifie une reproduction cognitive humaine. Baseline historique : https://github.com/gat45/ever-gost/actions/runs/48820227152.

## 1. Analyse des interactions

- [x] Propositions avec message, contexte, raison, portée et polarité.
- [x] Extraction heuristique avec négation, citations et commandes d'arrêt.
- [x] Interface d'extraction sémantique locale et validation stricte de ses preuves ; tests protocole.
- [x] Répétitions conservées comme événements distincts, réimports dédupliqués.
- [ ] Mesurer intentions implicites, associations d'idées, curiosité et anticipation sur données personnelles.
- [ ] Évaluer les interprétations de satisfaction, changements de stratégie et biais sans les inventer.

## 2. Mémoire

- [x] JSON, JSONL et export ChatGPT ; branche active uniquement.
- [x] Import local memellm Markdown, hashes, statuts et remplacement de versions.
- [x] Adaptateur snapshot memellm schema 1 de la PR nº 2 ; tests de contrat.
- [x] Mémoire persistante, recherche lexicale, provenance, scopes, sauvegarde et oubli.
- [x] Import explicite des tables prototype sans approbation automatique.
- [x] Rappel vectoriel borné (hash lexical par défaut, encodeur sémantique local optionnel), associations à un saut et transfert explicite de méthodes.
- [ ] Index ANN persistant et graphe général traversable ; validation empirique des embeddings sur corpus réel.
- [ ] Consolidation sémantique autonome et politique temporelle validée.

## 3. Apprentissage

- [x] Validation/refus des interprétations, opposition confirmée, règle locale prioritaire.
- [x] Révision du profil, révocation, traçabilité et compteur de version.
- [x] Paires de préférence explicites exportables pour DPO, avec provenance et séparation des jeux.
- [x] Retour d’expérience explicite, réutilisation contextuelle et indicateurs automatiques de processus ; évaluations humaines longitudinales séparées.
- [ ] Extraction automatique de stratégies validées et mesure prospective sur un corpus personnel.
- [ ] LoRA réel, protection contre l'oubli et restauration de versions complètes du profil.

## 4. Recherche agentique

- [x] Planification, exploration, réponse, critique et verdict ; une révision bornée.
- [x] Points de reprise, budgets persistants, arrêt contrôlé et gestion des erreurs.
- [x] Récupération HTTPS limitée pour GitHub, arXiv, HF, Reddit et ByHand.
- [x] Découverte arXiv/GitHub/HF et contrôle des URLs citées.
- [x] Suivi optionnel de références publiques déjà découvertes, jusqu’à deux tours bornés, et seconde critique après révision.
- [ ] Agents indépendants, plans dynamiques généraux et veille programmée.
- [ ] Expérimentation réelle dans des environnements autorisés ; aucune exécution shell par le modèle.

## 5. Runtime et interface

- [x] Client local `/v1/chat/completions`, limites, erreurs et tests HTTP.
- [x] CLI installable, mode préparation hors ligne, API et interface Web locale.
- [x] Validation des préférences, historique, reprise et annulation depuis l'interface.
- [ ] Modèle réel choisi et benchmarké ; choix dynamique de modèles.
- [ ] ToRc, CUDA, Hexagon, XDNA2, Orange Pi : intégrations et mesures spécifiques.
- [ ] Application Android native, voix et service installé au démarrage.

## 6. Évaluation et protection des données

- [x] Tests unitaires, régression, intégration CLI et parcours HTTP complet simulé.
- [x] Découpage chronologique par conversation, interdiction de fuite directe des annotations.
- [x] Comparaison générique/personnalisée, accord exact, F1 et Brier sous conditions.
- [x] Base locale, permissions, provenance, audit des modifications et purge.
- [x] API loopback authentifiée ; contenus importés sans autorité d'exécution.
- [ ] Fidélité personnelle, prédiction d'objections, rétention, dérive et calibration mesurées.
- [ ] Chiffrement, gestion des clés et contrôles d'accès multi-utilisateur.
- [ ] Résistance aux injections évaluée sur corpus dédié ; les restrictions d'outils ne prouvent pas une immunité du modèle.

## 7. Réactions et interopérabilité — 0.3

- [x] Prédiction depuis un rapport brut, sources, objections, pistes et abstention.
- [x] Préférences validées et mémoire bornée ; contexte explicite filtré par portée projet.
- [x] Mode générique sans accès à la mémoire personnelle.
- [x] Appel local et pont préparation → modèle hôte → validation.
- [x] MCP stdio en lecture seule et CLI de préparation, prédiction, gel et évaluation.
- [x] Prédictions figées, réponses humaines séparées, comparaisons appariées et cas en attente non notés.
- [x] Premier pilote via des agents hôtes distincts ; défaut de mélange de projets conservé et corrigé par filtrage explicite.
- [ ] Accord avec les réactions réelles de l'utilisateur sur plusieurs cas tenus à l'écart de l'apprentissage.
- [ ] Isolation chronologique automatique et sélection exhaustive du corpus personnel.
- [ ] Connexion distante installée dans ChatGPT ; l'usage actuel passe par le processus local de l'hôte.

## Dépendances réelles pour la suite

Un modèle local accessible est nécessaire pour valider la génération sur les appareils de l'utilisateur. Le pont peut aussi utiliser le modèle de l'hôte. Des conversations autorisées et des cas annotés restent nécessaires pour mesurer la fidélité. Le matériel cible est nécessaire pour certifier ses runtimes. Le dépôt public contient uniquement le moteur, ses tests et des exemples synthétiques.

