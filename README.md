# Comic Translate : votre fournisseur IA personnel

Utilisez **votre propre fournisseur IA** (OpenAI, Anthropic, ou tout service
compatible) avec **votre clé API**, **votre identifiant de modèle** et **votre
URL de base**, sans compte Comic Translate ni crédits.

Ce dépôt contient deux choses :

| Élément | Rôle |
|---|---|
| **La version source personnalisée** | l'application complète, avec une page de configuration des fournisseurs IA dans les réglages |
| **L'injecteur** (`injector/`) | adapte l'application officielle 3.0.5 déjà installée, sans modifier son exécutable |

## Ce qu'il faut faire (résumé)

1. Installer Python 3.10+ et les dépendances.
2. Configurer votre fournisseur (clé, modèle, URL) **dans l'application**.
3. Choisir **AI Provider** comme traducteur.
4. Lancer la traduction.

## Prérequis et installation

| Élément | Obligatoire ? | Remarque |
|---|---|---|
| Windows | oui | Windows 10 ou 11 |
| Python 3.10 ou plus récent | oui | pour lancer la version source |
| Connexion internet | oui | pour joindre votre fournisseur IA |

### 1. Installer Python (une seule fois)

1. Téléchargez Python 3.10+ sur <https://www.python.org/downloads/>.
2. **Cochez « Add python.exe to PATH »** pendant l'installation.
3. Vérifiez dans une invite de commandes : `python --version`.

### 2. Installer les dépendances du projet (une seule fois)

Dans le dossier du projet :

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Configuration de votre fournisseur IA

### Dans l'application

1. Lancez l'application (voir ci-dessous).
2. Ouvrez **Réglages → AI Providers**.
3. Renseignez :

| Champ | Exemple | Rôle |
|---|---|---|
| **AI Provider** | `OpenAI-compatible` | le type de service (détermine le protocole) |
| **API Key** | votre clé | stockée dans le Credential Manager Windows, jamais en clair |
| **Model** | `XR/gemini-3.8-flash` | libre, sans liste figée |
| **API URL** | `https://ai.xrouters.xyz/v1` | obligatoire et modifiable |

4. Cliquez sur **Test connection** : une vraie requête vérifie la clé, l'URL,
   le modèle et le protocole.
5. Cliquez sur **Save**.

### Puis dans les outils

Ouvrez **Réglages → Tools** et choisissez **AI Provider** dans la liste
« Translator ».

C'est le seul mode qui ne demande ni connexion ni crédits : les autres modèles
du menu restent ceux du compte Comic Translate, et exigent une connexion.

## Lancer l'application

Double-cliquez sur **`setup\1 - Launch Comic Translate.bat`**
(ou `python comic.py` depuis le dossier du projet).

## Protocoles pris en charge

| Fournisseur | Protocole | Authentification |
|---|---|---|
| OpenAI | OpenAI | `Authorization: Bearer` |
| Anthropic | Anthropic | `x-api-key` + `anthropic-version` |
| Compatible OpenAI | OpenAI | `Authorization: Bearer` |
| Compatible Anthropic | Anthropic | `x-api-key` |

Les deux protocoles ne sont pas interchangeables : choisissez celui qui
correspond à votre service.

## URL personnalisées et sécurité

- L'URL est toujours modifiable : mettez l'adresse de base, **sans** la route
  finale (`/chat/completions` pour OpenAI, `/v1/messages` pour Anthropic).
- Les URL pointant vers `localhost` ou un réseau privé sont refusées par
  défaut : cochez **Allow local endpoints** si c'est voulu.
- Les clés ne sont jamais écrites dans les fichiers du projet ni dans les
  journaux : elles vont dans le coffre du système, et sont masquées dans les
  messages d'erreur.
- La clé peut être modifiée ou supprimée (**Delete stored key**).

## L'injecteur (application 3.0.5 déjà installée)

```bat
rem état de l'installation
python injector\ct_injector.py --status

rem appliquer ou réappliquer
python injector\ct_injector.py --apply --port 8765

rem tout remettre d'origine
python injector\ct_injector.py --restore
```

Le relais local (`injector/translate_proxy.py`) répond à la traduction, au
catalogue et au solde de l'application. Il n'écoute que sur `127.0.0.1`.

Limite connue : l'application 3.0.5 peut encore bloquer un lot avant d'appeler
le relais si son solde interne est vide. La traduction d'une page isolée
fonctionne.

## Tests

```bat
rem tests du relais, de l'injecteur et de la couche fournisseurs
.venv\Scripts\python.exe -m pytest tests -q

rem tests du panneau AI dans un vrai navigateur (Chrome requis)
python tests\test_panel_browser.py
```

Aucun test n'utilise de vraie clé API : les appels fournisseurs sont simulés.

## Comment tester votre configuration

1. **Test connection** dans les réglages : doit afficher un ✓.
2. Importez un comic et cliquez sur **Traduire** avec **AI Provider**.
3. Si ça échoue, le message indique la cause : clé invalide, modèle
   introuvable, URL incorrecte, erreur de connexion, ou incompatibilité de
   protocole.

## Dépannage

| Problème | Solution |
|---|---|
| « The AI Provider is not configured yet » | renseignez le modèle et l'URL, puis Save |
| `✗ Invalid API key.` | vérifiez la clé (et qu'elle autorise ce modèle) |
| `✗ Model not found` | l'identifiant du modèle ne correspond pas au fournisseur |
| `✗ Incorrect URL.` | URL invalide, ou adresse locale sans « Allow local endpoints » |
| La traduction ne passe pas par votre modèle | vérifiez que **AI Provider** est bien choisi dans Tools |
| L'app demande une connexion | vous avez choisi un modèle du compte : passez sur AI Provider |

## Licence et attribution

Projet distribué sous licence **Apache-2.0** : voir [`LICENSE`](LICENSE).
Il s'appuie sur Comic Translate, créé par ogkalu2
(https://github.com/ogkalu2/comic-translate), sous la même licence. Les
mentions de copyright et d'attribution Apache-2.0 du projet d'origine sont
conservées.
