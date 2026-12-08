# Jeu de Morpion (Tic-Tac-Toe) — Backend C99 & Front-End Web

Application complète implémentant le jeu du Morpion pour 2 joueurs en local, contre l'ordinateur (mode bonus), ou **en ligne en temps réel entre amis** via WebSockets, composée :
1. D'un **moteur métier en C99** (`src/morpion.c`, `include/morpion.h`) utilisable en console (`src/main.c`) ou via une passerelle JSON (`src/bridge.c` avec validation sans état `CHECK_MOVE` pour les parties en ligne).
2. D'une **passerelle HTTP + WebSocket en Python 3** (`server/app.py`, `server/ws.py`, `server/rooms.py`, bibliothèque standard uniquement) écoutant sur `0.0.0.0` et sur le port dynamique `PORT` (défaut `8000`).
3. D'un **front-end web** (`frontend/index.html`, `frontend/styles.css`, `frontend/app.js`) compatible `ws://` en local et `wss://` sur Render.

---

## Architecture et structure du projet

```text
morpion-c/
├── include/
│   └── morpion.h          # Constantes, types et prototypes publics du moteur C
├── src/
│   ├── main.c             # Application console autonome
│   ├── morpion.c          # Logique métier du jeu (grille, victoire, IA, saisies)
│   └── bridge.c           # Passerelle JSON stdin/stdout pour le serveur web
├── server/
│   ├── app.py             # Serveur HTTP/WebSocket Python 3 (ecoute 0.0.0.0:$PORT)
│   ├── ws.py              # Implémentation RFC 6455 WebSocket (keep-alive Render)
│   └── rooms.py           # Salles en mémoire, codes courts et expiration 30 min
├── frontend/
│   ├── index.html         # Structure sémantique de l'interface web
│   ├── styles.css         # Styles, animations et responsive
│   └── app.js             # Logique client et appels API vers le moteur C
├── tests/
│   └── test_morpion.c     # Tests unitaires C (8 alignements, nul, cases libres, IA)
├── Dockerfile             # Image Docker Linux (gcc + compilation C + serveur Python)
├── .dockerignore          # Exclusions du contexte de build Docker
├── .gitignore             # Exclusions Git (binaires locaux, caches, .env, etc.)
├── requirements.txt       # Dépendances Python (aucune dépendance externe requise)
├── Makefile               # Compilation C et exécution des tests unitaires
└── README.md              # Documentation et guide de déploiement
```

---

## Compilation locale du backend C

### Sous Windows PowerShell (avec Dev-C++ / MinGW64)

```powershell
cd "C:\Users\LBS-PC\.gemini\antigravity\scratch\morpion-c"
$gcc = "C:\Program Files (x86)\Dev-Cpp\MinGW64\bin\gcc.exe"

# 1. Version console classique
& $gcc -std=c99 -Wall -Wextra -Werror -pedantic -Iinclude src/main.c src/morpion.c -o morpion.exe

# 2. Passerelle requise pour l'interface web
& $gcc -std=c99 -Wall -Wextra -Werror -pedantic -Iinclude src/bridge.c src/morpion.c -o morpion_bridge.exe

# 3. Tests unitaires
& $gcc -std=c99 -Wall -Wextra -Werror -pedantic -Iinclude tests/test_morpion.c src/morpion.c -o test_morpion.exe
```

### Sous Linux / macOS / MSYS2

```bash
make
make test
```

---

## Lancement en local

1. Assurez-vous que `morpion_bridge.exe` (Windows) ou `morpion_bridge` (Linux/macOS) est compilé à la racine du projet.
2. Lancez le serveur :

```powershell
cd "C:\Users\LBS-PC\.gemini\antigravity\scratch\morpion-c"
python server/app.py --open
```

Le serveur écoute sur `0.0.0.0:8000` (ou sur `$PORT` si la variable d'environnement est définie) et est accessible sur `http://127.0.0.1:8000`.

Pour la version console ou les tests unitaires :

```powershell
.\morpion.exe
.\test_morpion.exe
```

---

## Déploiement gratuit sur Render via GitHub (Docker)

### 1. Initialiser Git et pousser le projet sur GitHub

Créez d'abord un dépôt vide sur GitHub (sans `README` ni `.gitignore` générés automatiquement), puis exécutez dans le dossier du projet :

```powershell
cd "C:\Users\LBS-PC\.gemini\antigravity\scratch\morpion-c"

git init
git branch -M main
git add .
git status
```

> Vérifiez dans `git status` qu'aucun binaire compilé (`*.exe`) ni fichier temporaire n'est suivi grâce au fichier `.gitignore`.

Puis effectuez le premier commit et envoyez le code sur GitHub (remplacez `<UTILISATEUR>` et `<DEPOT>`) :

```powershell
git commit -m "Initial commit: Morpion C99 + Front-End Web + Docker"
git remote add origin https://github.com/<UTILISATEUR>/<DEPOT>.git
git push -u origin main
```

### 2. Configurer le service sur Render

1. Connectez-vous sur [Render](https://render.com) et cliquez sur **New +** > **Web Service**.
2. Sélectionnez votre dépôt GitHub `<UTILISATEUR>/<DEPOT>`.
3. Renseignez les paramètres suivants :
   - **Name** : `morpion-c` (ou le nom de votre choix)
   - **Language / Environment** : `Docker` (détecté automatiquement via le `Dockerfile`)
   - **Branch** : `main`
   - **Region** : `Frankfurt (EU Central)` (ou la région la plus proche)
   - **Root Directory** : *(laisser vide)*
   - **Dockerfile Path** : `./Dockerfile`
   - **Docker Build Context Directory** : `.`
   - **Docker Command** : *(laisser vide — le `CMD` du `Dockerfile` lance `python server/app.py`)*
   - **Instance Type** : `Free`
   - **Health Check Path** *(dans Advanced, optionnel)* : `/healthz`
   - **Environment Variables** : aucune variable manuelle requise (`Render` injecte automatiquement `PORT`, lu dynamiquement par `server/app.py` qui écoute sur `0.0.0.0`).
4. Cliquez sur **Deploy Web Service**.

Render construira l'image Linux définie dans le `Dockerfile` (installation de `gcc`, compilation de `morpion_bridge` et `morpion`, exécution des tests unitaires C), puis démarrera le serveur sur `0.0.0.0:$PORT`.
