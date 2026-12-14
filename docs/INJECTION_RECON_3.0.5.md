# Reconnaissance : injection dans Comic Translate 3.0.5 (Windows)

Document de référence pour l'outil d'injection. Rien ici n'est supposé : chaque
point a été vérifié sur l'installation réelle.

## 1. Installation étudiée

- Chemin : `%LOCALAPPDATA%\com.comiclabs.comictranslate\stable\app\`
- Version installée : **3.0.5** (`resources/version.json`), canal `stable`
- Contenu : `Comic Translate.exe` (~20-29 Mo) + `resources/`
- Mise à jour : `https://updates.comic-translate.com`, fichier
  `.update/pending.json` (type `swap`, avec sha256)

## 2. Architecture réelle (vérifiée)

L'application installée **n'est pas** l'application Qt du dépôt source public
(`ogkalu2/comic-translate`, v3.0.3). C'est une architecture différente :

| Couche | Technologie | Preuve |
|---|---|---|
| Coque native | **Wails** (Go) | chaînes `http://wails.localhost/*`, `wails:non-client-region` dans l'exe |
| Interface | Webview + bundles **Vite/JavaScript minifiés** | `resources/views/desktop/assets/*.js` (2,7 Mo) |
| Backend inférence | **Python embarqué** dans l'exe | chaînes `pythonCredentials`, `onnxruntime`, modèles ONNX |
| Échange UI ↔ backend | HTTP local sur `127.0.0.1` | chaînes `127.0.0.1:0`, `http://127.0.0.1:` |

Le dépôt public n'a pas été mis à jour pour cette architecture : ses tags
`v3.0.0` à `v3.0.3` pointent tous vers le même commit (mode Qt). Le code source
de la 3.0.5 n'est pas publié.

## 3. Point d'injection identifié

Les appels réseau partent du frontend vers une API distante :

```js
const Ks = { siteBaseUrl: "https://www.comic-translate.com",
             apiBaseUrl: "https://api.comic-translate.com" };
```

Routes utilisées :

| Route | Usage |
|---|---|
| `/auth/v1/token`, `/auth/v1/validate`, `/auth/v1/user_info` | connexion au compte |
| `/api/v1/ocr` | reconnaissance de texte |
| `/api/v1/translate` | **traduction (cible principale)** |
| `/api/v1/client-catalog` | catalogue des modèles disponibles |

Format de la requête de traduction :

```json
POST /api/v1/translate
{
  "translator": "...", "source_language": "...", "target_language": "...",
  "texts": [{"id": 0, "text": "..."}],
  "extra_context": "...", "image_base64": "..."
}
```

### Pourquoi c'est injectable

1. Les fichiers de l'interface sont **sur le disque**, pas embarqués dans l'exe
   (vérifié : le contenu de `index.html` et les noms de bundles ne sont pas
   présents dans le binaire).
2. Ce sont des fichiers **texte** (JS minifié, non chiffré).
3. La constante `apiBaseUrl` est une simple chaîne modifiable.

## 4. Ce qu'il faut injecter

Approche retenue : un **proxy HTTP local** en Python.

1. Modifier `apiBaseUrl` dans les bundles pour pointer vers
   `http://127.0.0.1:<port>`.
2. Le proxy relaie tout vers `https://api.comic-translate.com` (connexion,
   OCR, catalogue restent inchangés) **sauf** `/api/v1/translate`, qui est
   traité localement avec le fournisseur configuré (OpenAI, Anthropic ou
   compatible).

Ainsi l'OCR, la détection, l'inpainting et le rendu continuent d'utiliser le
backend embarqué : on ne touche qu'à la traduction.

## 5. Contraintes découvertes

- **Jeton obligatoire** : `requestWithAuth` lève
  `Missing Comic Translate access token` avant tout appel. L'utilisateur doit
  donc rester connecté à son compte, ou l'injecteur doit fournir un jeton
  factice (à tester avec prudence).
- **Mises à jour** : une mise à jour remplace les fichiers et écrase les
  modifications. L'injecteur doit pouvoir être relancé (sauvegarde des
  originaux + réapplication).
- **Lancement** : le proxy doit tourner quand l'application tourne. Un
  lanceur (raccourci « Comic Translate (custom) ») qui démarre le proxy puis
  l'app est la solution la plus simple et la plus sûre.
- **Port** : à choisir dynamiquement et à réinjecter, ou fixe (ex. 8765) avec
  vérification de disponibilité.
- **Signature** : l'exe n'est pas modifié, seule l'interface l'est.

## 6. Éléments réutilisables déjà écrits

Le paquet `modules/translation/providers/` (protocoles OpenAI/Anthropic,
client HTTP avec retries, validation d'URL, masquage des clés, stockage
sécurisé) sert directement au point `/api/v1/translate` local.

## 7. Risques

| Risque | Impact | Atténuation |
|---|---|---|
| Bundle minifié modifié | App cassée | Sauvegarde + restauration automatique |
| Mise à jour | Injection perdue | Réappliquer après mise à jour |
| Format de réponse différent | Traduction vide | Tests avec pages réelles, repli sur l'API d'origine |
| Port occupé | Proxy inaccessible | Choix dynamique du port |

## 8. Prochaines étapes

1. Écrire `ct_injector.py` : détection de l'installation, sauvegarde, patch,
   restauration.
2. Écrire le proxy `translate_proxy.py` (réutilise le paquet providers).
3. Page de configuration des fournisseurs (clé, modèle, URL, test).
4. Lanceur + raccourci.
5. Tests : simulation de requête `/api/v1/translate`, aller-retour de
   sauvegarde/restauration.
