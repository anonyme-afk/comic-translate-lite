# Comic Translate : fournisseur IA personnalisé (injecteur Windows)

Utilisez **votre propre fournisseur IA** (OpenAI, Anthropic, ou tout service
compatible) avec **votre clé API**, **votre identifiant de modèle** et **votre
URL de base**, dans l'application Comic Translate 3.0.5 déjà installée sous
Windows.

L'outil ne modifie **pas** l'exécutable de l'application. Il adapte uniquement
les fichiers de son interface web embarquée, avec **sauvegarde** et
**restauration** possibles à tout moment.

## Comment ça marche

```
Comic Translate 3.0.5  ──►  relais local (127.0.0.1)  ──►  votre fournisseur IA
      interface                 injector/translate_proxy.py       (OpenAI, Anthropic,
      inchangée                                                   ou compatible)
```

1. **`ct_injector.py`** fait pointer l'URL de l'API de l'application vers un
   relais local, en sauvegardant les fichiers d'origine.
2. **`translate_proxy.py`** reçoit les demandes de traduction et les envoie à
   **votre** fournisseur, avec **votre** clé, **votre** modèle et **votre** URL.
   Tout le reste (connexion, OCR, catalogue) est relayé tel quel vers le
   service d'origine, sans modification.
3. L'OCR, la détection des bulles, l'inpainting et le rendu continuent
   d'utiliser le moteur embarqué de l'application : seule la traduction change.

## Prérequis

- Windows
- Comic Translate 3.0.5 installé
  (par défaut `%LOCALAPPDATA%\com.comiclabs.comictranslate\stable\app`)
- Python 3.10 ou plus récent

```bat
python -m pip install -r requirements.txt
```

## Explication du fonctionnement, et ce que vous devez faire

### Ce que fait chaque pièce

| Pièce | Rôle | Fait-elle appel à vous ? |
|---|---|---|
| `ct_injector.py` | Fait pointer l'interface de l'app vers le relais local, avec sauvegarde et restauration | Non, automatique |
| `translate_proxy.py` | Reçoit les demandes de traduction et les envoie à **votre** fournisseur | Non, il tourne en arrière-plan |
| `provider_settings_ui.py` | Fenêtre de saisie de la clé, du modèle et de l'URL, avec test | **Oui**, une seule fois |
| `provider_panel.js` | Panneau **AI** intégré à l'application (mêmes réglages) | **Oui**, une seule fois |
| `ct_launcher.py` | Réapplique l'injection, démarre le relais, lance l'app, arrête le relais | Non, un double-clic |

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

Tout le reste (connexion au compte, OCR, catalogue) est relayé tel quel vers le
serveur d'origine : l'app se comporte comme avant, sauf pour la traduction.

### Ce que vous devez faire

**Une seule fois :**

1. Installer Python 3.10+ et les dépendances :
   `python -m pip install -r requirements.txt`
2. Configurer votre fournisseur, au choix :
   - **dans l'application** : un bouton **AI** en bas à gauche ouvre le panneau
     (fournisseur, clé, modèle, URL) ;
   - **dans une fenêtre séparée** : `injector\Configure AI Provider.bat`.
3. Choisir votre fournisseur, coller votre **clé API**, saisir le
   **modèle** et l'**URL**.
4. Cliquer sur **Test connection** : si c'est vert, tout est bon.
5. Cliquer sur **Save**.

**À chaque utilisation :**

- Double-cliquer sur `injector\Launch Comic Translate (custom).bat`
  (au lieu de lancer Comic Translate directement).

**Après une mise à jour de Comic Translate :**

- Rien de spécial : le lanceur réapplique l'injection tout seul.

**Si vous voulez tout remettre d'origine :**

- `python injector\ct_injector.py --restore`

### À savoir

- Vous restez connecté à votre compte Comic Translate : l'application exige
  un jeton pour fonctionner.
- La consommation (et donc le coût éventuel) est celle de **votre**
  fournisseur, selon ses tarifs : l'app ne facture plus de crédits pour la
  traduction.
- Vos clés ne sont jamais écrites en clair dans le projet ni dans les
  journaux : elles vont dans le Credential Manager Windows.

## Démarrage rapide

### 1. Configurer votre fournisseur

Double-cliquez sur **`injector\Configure AI Provider.bat`** (ou lancez
`python injector\ct_launcher.py --configure`).

| Champ | Exemple |
|---|---|
| AI Provider | `OpenAI`, `Anthropic`, `OpenAI-compatible`, `Anthropic-compatible` |
| API Key | votre clé (stockée dans le Credential Manager Windows) |
| Model | `gpt-4.1-mini`, `claude-sonnet-4-6`, ou n'importe quel identifiant |
| API URL | `https://api.openai.com/v1`, `https://api.anthropic.com`, ou la vôtre |

Cliquez sur **Test connection** : une vraie requête vérifie la clé, l'URL, le
modèle et le protocole. Puis **Save**.

### 2. Lancer l'application

Double-cliquez sur **`injector\Launch Comic Translate (custom).bat`**.

Le lanceur applique l'injection si nécessaire, démarre le relais, ouvre
Comic Translate, puis arrête le relais à la fermeture.

### 3. Après une mise à jour de l'application

Une mise à jour remplace les fichiers de l'interface. Relancez simplement le
lanceur : il réapplique l'injection automatiquement.

## Utilisation en ligne de commande

```bat
rem état de l'installation
python injector\ct_injector.py --status

rem appliquer ou réappliquer l'injection
python injector\ct_injector.py --apply --port 8765

rem tout remettre d'origine
python injector\ct_injector.py --restore

rem lancer seulement le relais (débogage)
python injector\translate_proxy.py --port 8765 --verbose
```

Options utiles : `--install-dir CHEMIN` si l'application est installée
ailleurs, `--port` pour changer le port du relais.

## Fournisseurs pris en charge

| Fournisseur | Protocole | Authentification |
|---|---|---|
| OpenAI | OpenAI | `Authorization: Bearer` |
| Anthropic | Anthropic | `x-api-key` + `anthropic-version` |
| Compatible OpenAI (serveurs locaux, agrégateurs, proxys) | OpenAI | `Authorization: Bearer` |
| Compatible Anthropic | Anthropic | `x-api-key` |

Pour en ajouter un, enregistrez un `ProviderSpec` dans
`modules/translation/providers/spec.py` : aucune autre modification n'est
nécessaire.

## Sécurité

- Les clés ne sont **jamais** écrites dans le code, la configuration du projet
  ni les journaux : elles vont dans le coffre du système (Credential Manager
  sous Windows), avec repli sur un fichier local restreint si aucun coffre
  n'existe.
- Les clés sont **masquées** dans les messages d'erreur et les journaux.
- Les URL personnalisées pointant vers `localhost` ou un réseau privé sont
  **refusées par défaut** (`Allow local endpoints` pour les autoriser
  explicitement).
- `--restore` remet l'interface d'origine et supprime la sauvegarde.

## Tests

```bat
.venv\Scripts\python -m pytest tests -q
```

Aucun test n'utilise de vraie clé API : les appels fournisseurs sont simulés
(`tests/conftest.py`), et les tests du relais démarrent un serveur HTTP local.

## Limites connues

- L'application 3.0.5 exige encore une connexion au compte Comic Translate :
  elle refuse les appels sans jeton. La traduction, elle, part bien vers votre
  fournisseur.
- Le format exact de la réponse du relais a été validé par tests unitaires et
  HTTP, mais pas encore sur toutes les pages d'un vrai comic.
- Une future mise à jour peut modifier la structure des fichiers de
  l'interface : `--status` le signalera et la reconnaissance sera à refaire.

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
