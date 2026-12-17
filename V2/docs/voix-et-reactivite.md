# Voix et réactivité : contrat d'intégration

Le micro sensé et le moteur de voix sont indépendants du routeur. Traiter un fragment ASR comme incomplet tant que le détecteur de fin de tour ne le confirme pas. Annuler la réponse audio sur une commande directe d'interruption ; laisser les citations et questions sur un mot en dehors des commandes. En cas de transcription ambiguë, demander une clarification.

La personnalité se manifeste dans le rythme, le registre, la concision et la répartie, non dans l'imitation vocale d'une personne réelle. Ne pas obliger une maxime par réponse ; la prosodie doit éviter de transformer toute phrase en sketch. Privilégier la vérité et les mesures sur un sujet technique.

Aucun modèle ASR/TTS ou avatar n'est livré. Vérifier séparément le temps de détection de fin de tour, les fausses interruptions, la qualité de transcription, les catégories de réaction, la réponse du LLM, puis la voix. Les tests de V2 sont textuels.
