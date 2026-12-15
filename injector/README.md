# Injecteur de fournisseur IA pour Comic Translate 3.0.5 (Windows)

Cet outil permet d'utiliser **votre propre fournisseur IA** (OpenAI, Anthropic, ou
tout service compatible) avec votre **clé API**, votre **identifiant de modèle** et
votre **URL de base**, dans l'application Comic Translate 3.0.5 déjà installée.

Il ne modifie **pas** l'exécutable. Il modifie uniquement les fichiers de
l'interface web embarquée, avec sauvegarde et restauration possible.

Le détail de la reconnaissance technique est dans
[`INJECTION_RECON_3.0.5.md`](INJECTION_RECON_3.0.5.md).

## Prérequis

- Windows, Comic Translate 3.0.5 installé (chemin par défaut :
  `%LOCALAPPDATA%\com.comiclabs.comictranslate\stable\app`)
- Python 3.10 ou plus récent (`python --version`)
- Ce dépôt récupéré sur votre ordinateur

## 1. Configurer votre fournisseur (clé, modèle, URL)

Deux méthodes, au choix :

- **Directement dans l'application** : après injection, un bouton **AI** apparaît
  en bas à gauche de Comic Translate. Il ouvre un panneau où vous choisissez le
  fournisseur, saisissez votre clé, le modèle et l'URL, puis **Test connection**
  et **Save**.
  - `Ctrl+Entrée` sauvegarde, `Échap` ferme.
  - Si vous avez tapé quelque chose, `Échap` ou un clic à côté demandent
    confirmation avant de fermer : une frappe accidentelle ne perd pas votre saisie.
  - **Test connection** n'enregistre rien : il teste seulement ce qui est affiché.
- **Depuis une fenêtre séparée** : double-cliquez sur
  **`setup/2 - Configure AI Provider.bat`** (ou `python injector/ct_launcher.py --configure`).

Dans les deux cas, la clé va dans le Credential Manager Windows et n'est jamais
écrite en clair dans les fichiers du projet.

La fenêtre permet de renseigner :

| Champ | Exemple |
|---|---|
| **AI Provider** | `OpenAI`, `Anthropic`, `OpenAI-compatible`, `Anthropic-compatible` |
| **API Key** | votre clé (stockée dans le Credential Manager Windows, jamais en clair) |
| **Model** | `gpt-4.1-mini`, `claude-sonnet-4-6`, ou n'importe quel identifiant |
| **API URL** | `https://api.openai.com/v1`, `https://api.anthropic.com`, ou votre URL |
| **Allow local endpoints** | à cocher seulement pour un serveur local (LM Studio, proxy interne) |

Le bouton **Test connection** effectue une vraie requête :

- `✓ Connection successful.` : la clé, l'URL et le modèle fonctionnent ;
- `✗ Invalid API key.` : clé refusée ;
- `✗ Model not found or unavailable.` : l'identifiant du modèle n'existe pas chez ce fournisseur ;
- `✗ Incorrect URL.` / `Connection error.` : URL inaccessible ;
- `✗ Protocol mismatch` : le type de fournisseur ne correspond pas à l'URL
  (par exemple OpenAI-compatible sur une URL Anthropic).

Cliquez sur **Save**. La clé peut être supprimée à tout moment avec
*Delete stored key*.

## 2. Lancer l'application

Double-cliquez sur **`setup/1 - Launch Comic Translate (custom).bat`**.

Le lanceur, dans l'ordre :

1. applique (ou réapplique) les modifications dans l'interface ;
2. démarre le relais local de traduction ;
3. démarre Comic Translate ;
4. arrête le relais quand l'application se ferme.

La traduction passe alors par votre fournisseur. La connexion au compte Comic
Translate reste nécessaire : l'application refuse les appels sans jeton.
L'OCR, la détection des bulles, l'inpainting et le rendu continuent d'utiliser le
moteur embarqué, inchangé.

> Le relais écoute sur `127.0.0.1` uniquement : c'est un lien interne entre
> l'application et l'outil. Vos requêtes IA partent bien vers **votre** URL, avec
> **votre** clé et **votre** modèle.

## 3. Après une mise à jour de Comic Translate

Une mise à jour remplace les fichiers de l'interface et efface les
modifications. Il suffit de relancer le lanceur : il réapplique l'injection
automatiquement.

## Ligne de commande

```bat
python injector\ct_injector.py --status
python injector\ct_injector.py --apply --port 8765
python injector\ct_injector.py --restore
python injector\translate_proxy.py --port 8765 --verbose
```

Options utiles :

- `--install-dir CHEMIN` : si Comic Translate est installé ailleurs ;
- `--restore` : remet l'interface d'origine (après une mise à jour maladroite) ;
- `--port` : port du relais (8765 par défaut).

## Ce que remplace le relais

| Fonction | Traitée par |
|---|---|
| Traduction (`/api/v1/translate`) | **votre fournisseur** via le relais |
| Liste des modèles (client-catalog) | le relais : votre modèle apparaît comme unique choix, libellé « (local) » |
| Connexion au compte, OCR, inpainting, rendu | le service d'origine, relayés sans modification |

Points importants :

- Le menu déroulant « Translator » de l'application n'affiche que les entrées
  du catalogue : avec le relais actif, vous y verrez **votre modèle (local)**.
  C'est normal et voulu : l'application valide chaque choix contre ce catalogue.
- Gardez **« Default »** comme moteur de reconnaissance de texte (OCR) dans les
  réglages de l'application. Le relais ne fait pas d'OCR : choisir un moteur
  distant (Gemini-2.5-Flash-Lite, Microsoft OCR) renvoie une erreur explicite.
- Les erreurs temporaires de l'agrégateur (502/503) sont retentées
  automatiquement ; si le problème persiste, l'application affiche un message
  du type « The AI provider had a temporary problem. Try again… ».

## Ce qui est modifié

| Élément | Modifié ? |
|---|---|
| `Comic Translate.exe` | **non** |
| Modèles ONNX, OCR, inpainting | **non** |
| `assets/*.js` (2 fichiers) | oui : l'URL de l'API pointe vers le relais |
| `assets/ct-provider-panel.js` | ajouté : le panneau de configuration |
| `index.html` | une balise `<script>` ajoutée pour charger le panneau |
| Sauvegarde des originaux | oui, dans `resources/views/desktop/.ct-injector-backup` |

`--restore` remet ces fichiers à l'identique (vérifié octet par octet) et supprime
le panneau.

## Limites connues

- La compatibilité exacte de la réponse du relais avec toutes les fonctions de l'app
  a été validée par tests unitaires et HTTP, mais pas encore sur toutes les pages
  d'un vrai comic. C'est l'étape suivante.
- Une mise à jour de l'application peut changer la structure des bundles :
  dans ce cas, `--status` indiquera que rien n'a été trouvé et il faudra refaire
  la reconnaissance.
- Si le port change, relancez le lanceur : il réinjecte le bon port.
