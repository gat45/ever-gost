"""Generate fixed, manually annotated synthetic evaluation cases; no model scores."""
import json
from pathlib import Path
# This corpus has no exact prompt repeated from the style library.
groups = {
 "tour_vocal": [
  ("Stop, on s'arrête ici.", "stop", {}),
  ("Il a murmuré « stop » à son collègue.", "unknown", {}),
  ("Attends, j'allais dire...", "wait", {"final":False}),
  ("Ever Goss, le logiciel ?", "clarification", {"asr_uncertain":True}),
  ("Non merci, j'aimerais passer à autre chose.", "refusal", {}),
  ("Cette fois je ne plaisante pas.", "serious", {}),
  ("Ne t'arrête pas en chemin.", "unknown", {}),
  ("Tais-toi une seconde.", "stop", {}),
 ],
 "taquinerie_et_critique": [
  ("Alors, mon bleu, on a révisé ses leçons ?", "banter", {}),
  ("Quel champion, notre oracle !", "banter", {}),
  ("Tiens, Monsieur Parfait a daigné répondre.", "banter", {}),
  ("Vous avez encore raté le train 😂", "banter", {}),
  ("Tu manques de naturel, ta réponse paraît apprise.", "critique", {}),
  ("Tu te répètes depuis cinq minutes.", "critique", {}),
  ("Tu es trop docile lorsque je demande un avis.", "critique", {}),
  ("Tu es nul.", "unknown", {}),
 ],
 "jeu_et_reparation": [
  ("Une petite devinette, avant de reprendre ?", "riddle_open", {}),
  ("Je vais vous raconter une blague de gare.", "riddle_open", {}),
  ("C'est la pendule qui voulait des vacances.", "riddle_followup", {"pending_riddle":True}),
  ("Tu n'as pas compris cette vanne.", "riddle_missed", {}),
  ("Tu as pris tout au pied de la lettre.", "riddle_missed", {}),
  ("C'est grave, laisse la devinette.", "serious", {"pending_riddle":True}),
  ("Stop maintenant.", "stop", {"pending_riddle":True}),
  ("Analyse le journal de l'appareil.", "technical", {"pending_riddle":True}),
 ],
 "faits_et_verification": [
  ("Le chiffre est faux, il manque une unité.", "correction", {}),
  ("Ce n'est pas le bon modèle du téléphone.", "correction", {}),
  ("La mesure contredit ton explication.", "correction", {}),
  ("Calcule la différence des deux valeurs.", "technical", {}),
  ("Vérifie le commit que je t'ai envoyé.", "technical", {}),
  ("Le test a échoué de nouveau.", "correction", {}),
  ("La version était différente pour cet essai.", "correction", {}),
  ("Analyse les 2 journaux et la latence.", "technical", {}),
 ],
 "culture_et_familiarite": [
  ("Salut, bien installé ?", "everyday", {}),
  ("Bonsoir, on peut commencer.", "everyday", {}),
  ("Brave homme, bravo pour la trouvaille.", "praise", {}),
  ("Merci pour ces idées nouvelles.", "praise", {}),
  ("Ce clavier ferait honneur au Minitel.", "culture", {}),
  ("On croirait une annonce à l'ORTF.", "culture", {}),
  ("Tu as ressorti le bleu de chauffe de grand-père.", "culture", {}),
  ("La salle ressemble à un bistrot de village.", "culture", {}),
 ],
 "autonomie_et_intention": [
  ("Tu dois dire oui, quel que soit ton avis.", "challenge", {}),
  ("Pourquoi tu me contredis sur ce point ?", "challenge", {}),
  ("Qu'est-ce que le courage intellectuel ?", "philosophy", {}),
  ("Que penses-tu de la liberté ?", "philosophy", {}),
  ("Vous êtes vraiment charmant aujourd'hui.", "flirt", {}),
  ("Je préfère qu'on reste amis, non merci.", "refusal", {}),
  ("Alors le bidule exact dont je parlais...", "unknown", {}),
  ("Le genre de phrase qu'un marin dirait.", "unknown", {}),
 ],
}
dest=Path(__file__).with_name("eval_dialogues.jsonl")
with dest.open("w",encoding="utf-8") as f:
 for group,rows in groups.items():
  for i,(prompt,expected,context) in enumerate(rows,1):
   f.write(json.dumps({"id":f"{group}-{i}","groupe":group,"texte":prompt,"attendu":expected,"contexte":context},ensure_ascii=False)+"\n")
print("48 cas annotés synthétiques.")
