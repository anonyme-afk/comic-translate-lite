# Comic Translate : fournisseur IA personnalisé (injecteur Windows)

Utilisez **votre propre fournisseur IA** (OpenAI, Anthropic, ou tout service
compatible) avec **votre clé API**, **votre identifiant de modèle** et **votre
URL de base**, dans l'application Comic Translate 3.0.5 déjà installée sous
Windows.

L'outil ne modifie **pas** l'exécutable de l'application. Il adapte uniquement
les fichiers de son interface web embarquée, avec **sauvegarde** et
**restauration** possibles à tout moment.

## Sommaire

- [Comment ça marche](#comment-ça-marche)
- [Ce que vous devez faire](#ce-que-vous-devez-faire)
- [Prérequis et installation](#prérequis-et-installation)
- [Configuration du fournisseur](#configuration-du-fournisseur)
- [Fournisseurs pris en charge](#fournisseurs-pris-en-charge)
- [Ligne de commande](#ligne-de-commande)
- [Après une mise à jour de l'application](#après-une-mise-à-jour-de-lapplication)
- [Sécurité](#sécurité)
- [Structure du projet](#structure-du-projet)
- [Dépannage](#dépannage)
- [Désinstallation](#désinstallation)
- [Tests et développement](#tests-et-développement)
- [Limites connues](#limites-connues)
- [Documentation détaillée](#documentation-détaillée)
- [Licence et attribution](#licence-et-attribution)

## Comment ça marche

```
Comic Translate 3.0.5  ──►  relais local (127.0.0.1)  ──►  votre fournisseur IA
      interface                 injector/translate_proxy.py       (OpenAI, Anthropic,
      inchangée                                                   ou compatible)
```

1. **`ct_injector.py`** fait pointer l'URL de l'API de l'application vers un
   relais local, en sauvegardant les fichiers d'origine, et ajoute un panneau
   de configuration dans l'interface.
2. **`translate_proxy.py`** reçoit les demandes de traduction et les envoie à
   **votre** fournisseur, avec **votre** clé, **votre** modèle et **votre** URL.
   Il sert aussi le catalogue de modèles : votre modèle apparaît dans le menu
   « Translator » de l'application. Le reste (connexion au compte, OCR,
   inpainting) est relayé tel quel vers le service d'origine.
3. L'OCR, la détection des bulles, l'inpainting et le rendu continuent
   d'utiliser le moteur embarqué de l'application : seule la traduction change.

Le chemin d'une traduction :

```
Vous cliquez sur « Traduire » dans Comic Translate
        │
        ▼
L'interface envoie POST /api/v1/translate  (au lieu du serveur Comic Translate)
        │
        ▼
Le relais local reçoit la demande (textes + contexte + image de la page)
        │
        ▼
Il construit la demande pour votre fournisseur (OpenAI, Anthropic, ou compatible)
        │
        ▼
Votre fournisseur répond, le relais renvoie le JSON attendu par l'app
        │
        ▼
Comic Translate affiche la traduction, comme d'habitude
```

| Pièce | Rôle | Fait-elle appel à vous ? |
|---|---|---|
| `ct_injector.py` | Fait pointer l'interface vers le relais, installe le panneau, sauvegarde et restaure | Non, automatique |
| `translate_proxy.py` | Reçoit les demandes de traduction et les envoie à **votre** fournisseur | Non, il tourne en arrière-plan |
| `provider_panel.js` | Panneau **AI** intégré à l'application (bouton en bas à gauche : clé, modèle, URL, test) | **Oui**, une seule fois |
| `provider_settings_ui.py` | Même configuration dans une fenêtre séparée | **Oui**, une seule fois (optionnel) |
| `ct_launcher.py` | Réapplique l'injection, démarre le relais, lance l'app, arrête le relais | Non, un double-clic |

## Ce que vous devez faire

**Une seule fois :**

1. Installer Python 3.10+ et les dépendances (voir ci-dessous).
2. Configurer votre fournisseur ([détails](#configuration-du-fournisseur)).

**À chaque utilisation :**

- Double-cliquer sur **`setup/1 - Launch Comic Translate (custom).bat`**
  (au lieu de lancer Comic Translate directement). Ce lanceur injecte si
  nécessaire, démarre le relais, ouvre l'app, puis arrête le relais quand vous
  fermez l'application.

**Après une mise à jour de Comic Translate :** rien de spécial, le lanceur
réapplique l'injection tout seul.

## Prérequis et installation

### 1. Ce qu'il faut avoir

| Élément | Obligatoire ? | Remarque |
|---|---|---|
| Windows | oui | Windows 10 ou 11 |
| Comic Translate 3.0.5 installé | oui | par défaut `%LOCALAPPDATA%\com.comiclabs.comictranslate\stable\app` |
| Python 3.10 ou plus récent | oui | pour faire tourner le relais et l'injecteur |
| Connexion internet | oui | pour joindre votre fournisseur IA et le serveur Comic Translate |

### 2. Installer Python (une seule fois)

1. Téléchargez Python 3.10+ sur <https://www.python.org/downloads/>.
2. Lancez l'installateur et **cochez « Add python.exe to PATH »** (indispensable,
   sinon les `.bat` ne trouveront pas Python).
3. Cliquez sur *Install Now*.

Vérifiez ensuite dans une invite de commandes :

```bat
python --version
```

Vous devez voir `Python 3.10.x` (ou plus récent). Si vous obtenez
« python n'est pas reconnu », Python n'est pas dans le PATH : réinstallez-le en
cochant la case, ou ajoutez-le manuellement au PATH.

### 3. Installer les dépendances du projet (une seule fois)

Ouvrez une invite de commandes **dans le dossier du projet**, puis :

```bat
python -m pip install -r requirements.txt
```

| Dépendance | À quoi elle sert | Sans elle ? |
|---|---|---|
| `keyring` | stocker les clés API dans le coffre du système (Credential Manager) | la clé serait gardée dans un fichier local moins sûr |
| `requests` | appels HTTP vers votre fournisseur | rien ne fonctionne |
| `PySide6-Essentials` | fenêtre de configuration `2 - Configure AI Provider.bat` | le panneau AI dans l'app reste utilisable |
| `pytest` | lancer les tests | optionnel, utile seulement pour développer |

Pour tout réinstaller proprement en cas de doute :

```bat
python -m pip install --upgrade -r requirements.txt
```

### 4. Aller plus loin

Voir [Configuration du fournisseur](#configuration-du-fournisseur) puis
[Ce que vous devez faire](#ce-que-vous-devez-faire).

## Configuration du fournisseur

Deux méthodes, au choix :

- **Dans l'application** : après injection, un bouton **AI** apparaît en bas à
  gauche de Comic Translate. Il ouvre un panneau où vous choisissez le
  fournisseur, saisissez votre clé, le modèle et l'URL, puis **Test
  connection** et **Save**.
- **Dans une fenêtre séparée** : **`setup/2 - Configure AI Provider.bat`**
  (ou `python injector\ct_launcher.py --configure`).

| Champ | Exemple |
|---|---|
| AI Provider | `OpenAI`, `Anthropic`, `OpenAI-compatible`, `Anthropic-compatible` |
| API Key | votre clé (stockée dans le Credential Manager Windows) |
| Model | `gpt-4.1-mini`, `claude-sonnet-4-6`, ou n'importe quel identifiant |
| API URL | `https://api.openai.com/v1`, `https://api.anthropic.com`, ou la vôtre |
| Allow local endpoints | à cocher seulement pour un serveur local (LM Studio, proxy interne) |

Le bouton **Test connection** effectue une **vraie** requête :

| Résultat affiché | Signification |
|---|---|
| `✓ Connection successful.` | la clé, l'URL, le modèle et le protocole fonctionnent |
| `✗ Invalid API key.` | clé refusée par le fournisseur |
| `✗ Model not found or unavailable.` | l'identifiant de modèle n'existe pas chez ce fournisseur |
| `✗ Incorrect URL.` | URL mal formée, ou adresse locale sans autorisation |
| `✗ Connection error.` | serveur injoignable (réseau, DNS, proxy, TLS) |
| `✗ Rate limit reached.` | trop de requêtes, réessayez plus tard |
| `✗ Protocol mismatch` | le type de fournisseur ne correspond pas à l'URL (ex. OpenAI-compatible sur une URL Anthropic) |

La clé peut être supprimée à tout moment (*Delete stored key*).

## Fournisseurs pris en charge

| Fournisseur | Protocole | Authentification |
|---|---|---|
| OpenAI | OpenAI | `Authorization: Bearer` |
| Anthropic | Anthropic | `x-api-key` + `anthropic-version` |
| Compatible OpenAI (serveurs locaux, agrégateurs, proxys) | OpenAI | `Authorization: Bearer` |
| Compatible Anthropic | Anthropic | `x-api-key` |

Les deux protocoles ne sont pas interchangeables : l'OpenAI utilise
`/chat/completions` avec `Bearer`, l'Anthropic utilise `/v1/messages` avec
`x-api-key` et un `max_tokens` obligatoire. Choisissez le fournisseur
correspondant à votre service.

Pour en ajouter un, enregistrez un `ProviderSpec` dans
`modules/translation/providers/spec.py` : aucune autre modification n'est
nécessaire.

## Ligne de commande

```bat
rem état de l'installation
python injector\ct_injector.py --status

rem appliquer ou réappliquer l'injection
python injector\ct_injector.py --apply --port 8765

rem tout remettre d'origine
python injector\ct_injector.py --restore

rem lancer seulement le relais (débogage)
python injector\translate_proxy.py --port 8765 --verbose

rem lancer l'app avec injection + relais
python injector\ct_launcher.py

rem ouvrir la fenêtre de configuration
python injector\ct_launcher.py --configure
```

Options utiles : `--install-dir CHEMIN` si l'application est installée
ailleurs, `--port` pour changer le port du relais. Si le port choisi est
occupé, le lanceur en prend un libre et réinjecte le bon port.

## Après une mise à jour de l'application

Une mise à jour remplace les fichiers de l'interface et efface les
modifications. Relancez simplement le lanceur : il réapplique l'injection
automatiquement. Si la structure des fichiers a changé, `--status` indiquera
que rien n'a été trouvé et la reconnaissance sera à refaire.

## Sécurité

- Les clés ne sont **jamais** écrites dans le code, la configuration du projet
  ni les journaux : elles vont dans le coffre du système (Credential Manager
  sous Windows), avec repli sur un fichier local restreint si aucun coffre
  n'existe.
- Les clés sont **masquées** dans les messages d'erreur et les journaux, y
  compris les fragments tronqués.
- Les URL personnalisées pointant vers `localhost` ou un réseau privé sont
  **refusées par défaut** (`Allow local endpoints` pour les autoriser
  explicitement).
- Le relais n'écoute que sur `127.0.0.1` : il n'est pas accessible depuis le
  réseau.
- `--restore` remet l'interface d'origine et supprime la sauvegarde.

## Structure du projet

```
README.md                    ce document
requirements.txt             dépendances de l'injecteur
setup/
  1 - Launch Comic Translate (custom).bat   a double-cliquer a chaque utilisation
  2 - Configure AI Provider.bat            configuration du fournisseur (cle, modele, URL, test)
injector/
  ct_injector.py             patch / restauration de l'interface 3.0.5
  translate_proxy.py         relais local (traduction, catalogue, configuration)
  local_catalog.py           catalogue local : votre modèle apparaît dans l'app
  provider_panel.js          panneau AI intégré à l'application
  provider_settings_ui.py    fenêtre de configuration séparée
  ct_launcher.py             lance tout (injection, relais, app)
  README.md                  guide de l'injecteur
modules/
  translation/providers/     couche fournisseurs (protocoles, client, clés)
  utils/paths.py             dossiers de données utilisateur
tests/                       tests automatisés (sans vraie clé API)
docs/
  INJECTION_RECON_3.0.5.md   ce qui a été vérifié techniquement
```

## Dépannage

| Problème | Cause probable / solution |
|---|---|
| « Could not connect to the local relay » dans le panneau | l'application a été lancée sans le lanceur : fermez-la et passez par `setup/1 - Launch Comic Translate (custom).bat` |
| La traduction échoue avec une erreur de connexion | le relais n'écoute pas sur le port attendu : relancez le lanceur (il réinjecte le bon port) |
| `✗ Invalid API key.` | clé incorrecte, expirée, ou non autorisée pour ce modèle |
| `✗ Model not found` | l'identifiant du modèle ne correspond pas à ce que le fournisseur propose |
| `✗ Incorrect URL.` | URL invalide, ou adresse locale : cochez « Allow local endpoints » si c'est voulu |
| Rien n'est modifié après `--apply` | installation introuvable : utilisez `--install-dir`, ou l'app a été mise à jour et sa structure a changé |
| L'app ne s'ouvre plus normalement | `python injector\ct_injector.py --restore` remet l'interface d'origine |

## Désinstallation

```bat
rem 1. remettre l'interface d'origine
python injector\ct_injector.py --restore

rem 2. supprimer les clés stockées
rem    (panneau AI -> Delete stored key, ou fenêtre de configuration)

rem 3. supprimer le dossier du projet
```

L'application Comic Translate elle-même n'est pas modifiée : elle reste
parfaitement installée et fonctionnelle.

## Tests et développement

```bat
rem tests du relais, de l'injecteur et de la couche fournisseurs
.venv\Scripts\python -m pytest tests -q

rem tests du panneau AI dans un vrai navigateur (Chrome requis)
python tests\test_panel_browser.py
```

Le panneau AI est testé de bout en bout dans un vrai navigateur : ouverture,
saisie, protection contre la fermeture accidentelle (Échap, clic à côté),
absence de fuite d'écouteurs, test de connexion sans sauvegarde, sauvegarde par
bouton et par Ctrl+Entrée, et préremplissage de l'URL au changement de
fournisseur.

Aucun test n'utilise de vraie clé API : les appels fournisseurs sont simulés
(`tests/conftest.py`), et les tests du relais démarrent un serveur HTTP local.
Les tests couvrent : la couche fournisseurs (protocoles, erreurs, rédaction
des clés, validation d'URL), le client HTTP (succès, 401, 404, 429 avec
réessai, URL invalide, test de connexion), l'injecteur (application,
idempotence, sauvegarde, restauration sans perte) et le relais (routes HTTP).

## Limites connues

- L'application 3.0.5 exige encore une connexion au compte Comic Translate :
  elle refuse les appels sans jeton. La traduction, elle, part bien vers votre
  fournisseur.
- Le catalogue de traducteurs affiché par l'application est remplacé par le
  relais : votre modèle apparaît comme unique choix (libellé « (local) »).
  C'est volontaire : l'app valide chaque choix contre ce catalogue.
- La traduction passe par le relais ; l'OCR reste celui de l'application
  (gardez « Default » comme moteur de reconnaissance de texte). Demander un
  moteur OCR distant à travers le relais renvoie une erreur explicite (501).
- Les erreurs temporaires du fournisseur (502/503 de certains agrégateurs)
  sont retentées automatiquement ; si le problème persiste, l'app affiche
  « The AI provider had a temporary problem. Try again… » au lieu du JSON brut.
- Une future mise à jour peut modifier la structure des fichiers de
  l'interface : `--status` le signalera et la reconnaissance sera à refaire.
- Le panneau AI a été vérifié par tests et lancement de l'application, mais
  pas visuellement (aucune capture d'écran disponible lors du développement).

## Documentation détaillée

- [`injector/README.md`](injector/README.md) : guide de l'injecteur.
- [`docs/INJECTION_RECON_3.0.5.md`](docs/INJECTION_RECON_3.0.5.md) : ce qui a
  été vérifié techniquement dans la 3.0.5 (architecture Wails/Python, routes
  HTTP, point d'injection).

## Licence et attribution

Ce projet est distribué sous licence **Apache-2.0** : voir [`LICENSE`](LICENSE).
Il s'appuie sur les concepts de Comic Translate, créé par ogkalu2
(https://github.com/ogkalu2/comic-translate), sous la même licence. Les
mentions de copyright et d'attribution Apache-2.0 du projet d'origine sont
conservées.
