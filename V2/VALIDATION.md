# Validation de référence — 17 décembre 2026

Base Ever-Gost 0.3.2 : commit 016d95810e6119cae39c1858a2e8cafe18dff477. Le banc local utilise les modules mémoire, goals et reactions et les deux suites de tests publiques correspondantes. Les autres suites du dépôt n'ont pas été rejouées.

- 43 tests existants de mémoire et de réactions : PASS.
- 16 méthodes de tests V2 : PASS, dont cinq contrôles du raccordement Ever-Gost.
- 48 situations synthétiques annotées de routage : 48/48.
- Vérification d'absence de passage implicite du profil dans les messages assistant ; aucun modèle, réseau, action ou modification du Store sur le pont de préparation.
- Les exemples de répliques sont distincts des textes des fixtures. Les fixtures sont conçues pour contrôler les règles et ne constituent pas une évaluation indépendante ou une mesure de qualité linguistique.
- L'état de personnalité est géré par l'appelant. Le routeur lexical peut manquer une ironie nouvelle. Aucun LLM, dialogue réel, appareil ni firmware n'a été testé.

Les logs sont fournis dans preuves/. L'ancien moteur reste inchangé. Le dossier V2 est une extension de référence facultative, non activée automatiquement dans la CLI existante.
