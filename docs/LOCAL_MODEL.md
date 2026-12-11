# Utiliser un modèle local, privé ou HTTPS distant

Ever-Gost utilise une API HTTP compatible avec `GET /v1/models` et
`POST /v1/chat/completions`. Le client ne télécharge aucun poids et ne lance pas
de serveur. Démarrez votre serveur de modèles avant d'utiliser ces commandes.
Le serveur llama.cpp documente ces routes :
https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md.

Les adresses, noms de modèles et chemins de ce guide sont des exemples
synthétiques. Remplacez-les par votre configuration locale. Exécutez les
commandes sur un ordinateur qui peut joindre le serveur choisi.

## 1. Choisir l'adresse

| Serveur | Exemple de base URL | Option nécessaire |
| --- | --- | --- |
| Même ordinateur | `http://127.0.0.1:8080/v1` | Aucune |
| Même ordinateur, IPv6 | `http://[::1]:8080/v1` | Aucune |
| Autre ordinateur sur le LAN privé | `http://192.168.10.20:8080/v1` | `--allow-private-network` |
| Serveur HTTPS explicitement choisi | `https://inference.example.org/v1` | `--allow-remote-host inference.example.org` |

`localhost` est remplacé par `127.0.0.1`. Les autres noms DNS nécessitent
l'autorisation HTTPS explicite décrite ci-dessous.
L'option privée autorise seulement les adresses IPv4 littérales des trois
plages RFC 1918 : `10.0.0.0/8`, `172.16.0.0/12` et `192.168.0.0/16`
(https://www.rfc-editor.org/rfc/rfc1918). Elle ne permet pas les adresses publiques,
les adresses link-local, les IPv6 privées, les IPv4 encapsulées dans IPv6 ou les
identifiants de zone IPv6. Elle doit être fournie à chaque commande concernée.
Aucune variable d'environnement n'active cette permission.

Pour un serveur distant, `--allow-remote-host` accepte un seul nom DNS exact,
en ASCII ou punycode, sans schéma, port, chemin, point final ni wildcard.
La Base URL doit utiliser HTTPS et nommer exactement cet hôte ; les différences
de casse sont normalisées. Un sous-domaine différent nécessite son propre
choix explicite. L'hôte est vérifié de nouveau avant chaque requête. Cette
permission n'est jamais activée par une variable d'environnement.

La vérification du certificat TLS reste active. L'autorisation porte sur le
nom choisi ; elle ne vérifie pas sa destination DNS, la configuration du serveur
ou le lieu d'exécution du modèle. La connexion doit encore être testée depuis
la machine qui exécute Ever-Gost. L'option utilise un endpoint déjà disponible
et ne crée aucun tunnel ni service exposé.

Les redirections HTTP et les proxys sont désactivés pour les appels au modèle.
Les URL contenant des identifiants, une query string ou un fragment sont refusées.
Cette option ne modifie pas les règles d'accès des sources de recherche ni
l'adresse d'écoute de l'interface web Ever-Gost.

HTTP ne chiffre pas la clé ni les messages en transit. Pour un LAN qui nécessite
du chiffrement, utilisez HTTPS avec un certificat valide pour l'adresse IP et
reconnu par Python. La vérification TLS reste active. La syntaxe du jeton suit
la RFC 6750 ; cela ne signifie pas que le transport HTTP respecte son exigence
TLS : https://www.rfc-editor.org/rfc/rfc6750.

## 2. Saisir une clé sans la placer dans une commande

Si le serveur exige une clé, placez-la dans une variable d'environnement du
processus. `--api-key-env` reçoit **le nom de la variable**, jamais sa valeur.
Ne mettez pas la clé dans une URL, un fichier du dépôt ou un argument de commande.

### Windows PowerShell

```powershell
$everGostSecret = Read-Host "Clé du serveur de modèles" -AsSecureString
$everGostKeyPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($everGostSecret)
try {
    $env:EVERGOST_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($everGostKeyPtr)
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($everGostKeyPtr)
}
Remove-Variable everGostSecret, everGostKeyPtr
```

### Bash

```bash
read -r -s -p "Clé du serveur de modèles : " EVERGOST_API_KEY
printf '\n'
export EVERGOST_API_KEY
```

La CLI utilise automatiquement `EVERGOST_API_KEY` lorsque cette variable existe.
Les exemples ci-dessous précisent son nom pour rendre la configuration visible.
Si le serveur n'utilise pas d'authentification, omettez `--api-key-env` et laissez
`EVERGOST_API_KEY` absente. Une variable explicitement demandée mais absente,
vide, trop longue ou contenant des caractères invalides provoque un échec avant
toute requête. Le préfixe `Bearer ` est ajouté par le client : ne le saisissez pas.

Après la session, retirez la variable :

```powershell
Remove-Item Env:EVERGOST_API_KEY
```

```bash
unset EVERGOST_API_KEY
```

La clé reste nécessairement accessible au processus qui envoie les requêtes.
Ever-Gost masque la valeur de l'en-tête dans les représentations de diagnostic
et ne l'enregistre pas dans sa base. Ne sérialisez pas les objets internes du
client ou les requêtes et n'activez pas de journalisation HTTP externe contenant
les en-têtes. Si le serveur renvoie la clé exacte dans un identifiant de modèle
ou dans le texte généré, le client refuse ce résultat avant sa transmission aux
fonctions qui peuvent l'enregistrer.

## 3. Identifier le modèle puis vérifier une génération

Première commande : un seul `GET /v1/models`, sans lire ni créer de base de mémoire.

```bash
python -m evergost model-check --base-url http://192.168.10.20:8080/v1 --allow-private-network --api-key-env EVERGOST_API_KEY
```

Si un seul identifiant est disponible, le résultat ressemble à ceci :

```json
{
  "status": "ok",
  "models": ["synthetic-model"],
  "catalog": [{"id": "synthetic-model", "owned_by": "llama.cpp", "context_length": 8192, "meta": {"n_ctx": 8192}}],
  "catalog_source": "server_declared",
  "model": "synthetic-model",
  "completion_checked": false
}
```

`catalog` conserve seulement les champs reconnus : `id`, `owned_by`,
`context_length` et `meta.n_ctx`, lorsque le serveur les fournit. La mention
`server_declared` signifie que ces informations viennent de sa réponse. Elles
ne prouvent ni le fournisseur réellement exécuté ni le trajet des données : un
serveur sur le LAN peut relayer une requête vers un autre fournisseur.

Si plusieurs modèles éligibles à la sélection automatique sont disponibles, le résultat contient
`"status": "selection_required"`, leur liste et `"model": null`. La découverte
a réussi ; le code de sortie est `0`. Choisissez un identifiant exact dans cette
liste pour la génération. Une liste vide provoque une erreur. Les modèles
annoncés par `owned_by: "atomic-embedding"` sont exclus des conversations.
Ceux annoncés par `owned_by: "remote"` nécessitent un choix explicite avec
`--model`. Une liste contenant seulement ces catégories renvoie également
`selection_required` ; elle ne déclenche aucune génération automatique.

Le contrôle suivant ajoute une seule requête de génération :

```bash
python -m evergost model-check --base-url http://192.168.10.20:8080/v1 --allow-private-network --api-key-env EVERGOST_API_KEY --model synthetic-model --completion
```

Le seul message envoyé est `Reply with OK only.` Le client demande au maximum
32 jetons, ou moins si `--max-tokens` est inférieur. Il vérifie une réponse
textuelle complète et ne l'affiche pas. `"completion_checked": true` confirme
que cette requête a réussi. Le contrôle ne mesure ni la qualité du raisonnement,
ni la conformité à un schéma JSON, ni la fidélité aux réactions d'une personne.
Un modèle qui consomme le petit budget en raisonnement peut échouer à ce contrôle
même si un appel normal avec un budget supérieur fonctionnerait.

`--model auto` sélectionne seulement un identifiant éligible unique, après
exclusion des deux catégories ci-dessus. Avec plusieurs modèles éligibles, ou
sans modèle éligible, une génération automatique échoue avant le `POST`.
Un fournisseur inconnu ou absent reste compatible avec les serveurs anciens ;
cela ne constitue pas une confirmation d'exécution locale. L'option `--model`
ou la variable `EVERGOST_MODEL` permet de fixer un identifiant. Le défaut historique
`local` reste utilisé par les commandes de génération ordinaires ; utilisez
`--model auto` ou l'identifiant annoncé par votre serveur.

### Même contrôle sur un hôte HTTPS autorisé

L'exemple suivant utilise uniquement un nom synthétique réservé aux exemples.
Remplacez les deux occurrences de l'hôte par le nom exact de votre endpoint :

```bash
python -m evergost model-check --base-url https://inference.example.org/v1 --allow-remote-host inference.example.org --api-key-env EVERGOST_API_KEY
```

Après avoir choisi un modèle annoncé par le catalogue :

```bash
python -m evergost model-check --base-url https://inference.example.org/v1 --allow-remote-host inference.example.org --api-key-env EVERGOST_API_KEY --model synthetic-model --completion
```

Les mêmes limites de réponse, protections des clés et règles de sélection
s'appliquent. Une erreur de certificat, un hôte différent, une redirection
ou une URL HTTP fait échouer la requête ; aucun repli non vérifié n'est tenté.
Ces exemples ne constituent pas une preuve de connexion au serveur personnel.

## 4. Utiliser le serveur dans Ever-Gost

Exemple de prédiction à partir d'une situation locale déjà préparée :

```bash
python -m evergost --db private/me.sqlite react predict private/situation.txt --base-url http://192.168.10.20:8080/v1 --allow-private-network --api-key-env EVERGOST_API_KEY --model auto --output private/prediction.json
```

Les mêmes options sont disponibles pour `run`, `resume`, `import --semantic`,
`serve` et `mcp`. Ces opérations peuvent envoyer au serveur la mémoire et le
contexte sélectionnés par leur fonction, contrairement au contrôle de santé.
Utilisez un serveur auquel vous avez choisi de confier ces données.

Pour le serveur MCP en stdio :

```bash
python -m evergost --db private/me.sqlite mcp --base-url http://192.168.10.20:8080/v1 --allow-private-network --api-key-env EVERGOST_API_KEY --model auto
```

L'entrée autonome `python -m evergost.mcp` accepte aussi ces options. Les sorties
de cette commande sont des messages MCP destinés au client qui la lance.

### API Python

```python
from evergost.llm import LocalLLM

model = LocalLLM(
    base_url="http://192.168.10.20:8080/v1",
    model="auto",
    allow_private_network=True,
    api_key_env="EVERGOST_API_KEY",
    timeout=30,
)
print(model.check())
```

`list_models()` renvoie les identifiants sans sélectionner de modèle.
`check(completion=True)` effectue le contrôle complet. `complete(messages)` et
`complete_json(messages)` conservent leur API ; avec `model="auto"`, le premier
appel sélectionne le modèle unique et les appels suivants réutilisent cet
identifiant. Un identifiant explicite permet d'appeler directement les
completions sur un serveur qui n'expose pas `/models`. La bibliothèque Python
lit une clé seulement lorsque `api_key_env` est donné explicitement. Dès qu'un
catalogue a été consulté, un identifiant annoncé comme modèle d'embeddings est
refusé pour la conversation, même s'il a été demandé explicitement.

Pour un endpoint distant, remplacez l'adresse et l'option réseau par :

```python
model = LocalLLM(
    base_url="https://inference.example.org/v1",
    model="auto",
    allow_remote_host="inference.example.org",
    api_key_env="EVERGOST_API_KEY",
)
```

### Points à vérifier avec Atomic Chat

Atomic Chat documente une API locale sur le port `1337` par défaut. Utilisez
la Base URL effectivement affichée dans l'application, avec son préfixe et son
port : un modèle de conversation doit être chargé et le serveur démarré.
La clé attendue est celle du serveur API Atomic Chat. Vérifiez aussi l'adresse
du serveur dans « Trusted Hosts » si un appel LAN renvoie `HTTP 403` ; cette
liste concerne l'adresse utilisée pour joindre le serveur, pas une liste des
ordinateurs clients. Voir le guide officiel :
https://atomic.chat/blog/guides/self-hosted-llm.

Le catalogue Atomic peut contenir des moteurs locaux, des fournisseurs distants
et le module d'embeddings. Le client conserve leur déclaration `owned_by` pour
permettre un choix explicite. Le label `atomic-embedding` est défini dans :
https://github.com/AtomicBot-ai/atomic-chat-core/blob/main/src/server/public/embedding.ts.
Le catalogue et ses champs de contexte sont définis dans :
https://github.com/AtomicBot-ai/atomic-chat-core/blob/main/src/server/public/listing.ts.

Le contrôle de texte ne garantit pas les réponses JSON utiles à Ever-Gost.
`complete_json` vérifie le JSON après génération ; il ne demande pas encore
`response_format` ni une génération contrainte par schéma. Les réglages de
raisonnement et les capacités JSON dépendent du moteur et de la version ; ils
doivent être vérifiés sur le modèle choisi avant un usage avec mémoire privée.

## Bornes et diagnostic

| Élément | Limite par défaut |
| --- | --- |
| Attente sur une opération réseau bloquante | 30 s ; `--timeout` accepte de plus de 0 à 300 s |
| Corps de réponse `/models` | 1 000 000 octets au maximum |
| Entrées de `/models` | 256, avant déduplication des identifiants |
| Identifiant de modèle | 256 caractères, sans caractères de contrôle |
| Fournisseur déclaré (`owned_by`) | 128 caractères, sans caractères de contrôle |
| Contexte déclaré (`context_length`, `meta.n_ctx`) | Entier de 1 à 10 000 000 ; information non vérifiée |
| Corps de réponse d'une génération | 4 000 000 octets |
| Corps envoyé pour une génération | 2 000 000 octets |
| Génération du contrôle de santé | Au plus 32 jetons |

Le timeout est celui des opérations bloquantes de `urllib`, pas une échéance
globale pour toute une commande ; le contrôle avec génération fait deux requêtes.
La bibliothèque accepte des budgets d'octets plus petits. Une erreur HTTP affiche
seulement son code, sans corps, motif, en-têtes ou exception réseau brute pouvant
contenir une clé. Les appels d'outils, le texte vide et les réponses tronquées au
budget de jetons sont refusés.

En cas d'erreur, vérifiez l'adresse, le port, le suffixe `/v1`, la disponibilité
du modèle et la variable de clé dans le même terminal. `HTTP 401` indique un
échec d'authentification ; `HTTP 404` peut indiquer une route incompatible.
Si `/models` est disponible mais la génération échoue, examinez les journaux
locaux du serveur et son format de réponse sans publier la clé.

## Vérification reproductible

```bash
python -m unittest tests.test_llm tests.test_llm_cli -v
```

Ces tests utilisent uniquement des serveurs HTTP synthétiques sur loopback.
Ils couvrent les échanges GET/POST, la clé dans l'en-tête prévu, son absence des
diagnostics, la sélection des modèles, le refus des autres classes d'adresses,
les fournisseurs déclarés, l'exclusion des embeddings, l'autorisation d'un hôte
HTTPS exact, les redirections, les proxys et les budgets. Les requêtes HTTPS
distantes sont simulées dans ces tests, sans contacter les hôtes d'exemple.
Ils ne constituent pas une
validation du serveur personnel, d'un appareil cible ou des performances du
modèle. Une vérification sur cet appareil nécessite d'y exécuter `model-check`
puis le contrôle avec génération et enfin un cas représentatif.

Référence Python pour les opérations réseau, les proxys et leur timeout :
https://docs.python.org/3/library/urllib.request.html.
