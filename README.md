# Tic-Tac-Toes By Slmn — Backend C99 & Front-End Web

Application complète implémentant **Tic-Tac-Toes By Slmn** pour 2 joueurs en local, contre l'ordinateur (**Facile**, **Moyen**, **Difficile / Minimax**), ou **en ligne en temps réel entre amis** via WebSockets sécurisés, composée :
1. D'un **moteur métier en C99** (`src/morpion.c`, `include/morpion.h`) utilisable en console (`src/main.c`) ou via une passerelle JSON (`src/bridge.c` avec validation sans état `CHECK_MOVE` pour les parties en ligne).
2. D'une **passerelle HTTP + WebSocket sécurisée en Python 3** (`server/app.py`, `server/ws.py`, `server/rooms.py`, bibliothèque standard uniquement) appliquant une politique **Zero Trust** côté serveur, écoutant sur `0.0.0.0` et sur le port dynamique `PORT` (défaut `8000`).
3. D'un **front-end web** (`frontend/index.html`, `frontend/styles.css`, `frontend/app.js`) compatible `ws://` en local et `wss://` sur Render.

---

## Architecture et structure du projet

```text
Morpions-push/
├── include/
│   └── morpion.h          # Constantes, types et prototypes publics du moteur C
├── src/
│   ├── main.c             # Application console autonome
│   ├── morpion.c          # Logique métier du jeu (grille, victoire, IA, saisies)
│   └── bridge.c           # Passerelle JSON stdin/stdout pour le serveur web
├── server/
│   ├── app.py             # Serveur HTTP/WebSocket Python 3 (timeout C 1.5s, 0.0.0.0:$PORT)
│   ├── ws.py              # Implémentation RFC 6455 WebSocket (keep-alive Render, anti-flood)
│   └── rooms.py           # Salles sécurisées, codes 6 car., rate-limiting, expiration 15 min
├── frontend/
│   ├── index.html         # Interface Tic-Tac-Toes By Slmn
│   ├── styles.css         # Styles, responsive mobile et animations
│   └── app.js             # Logique client Zero-Trust (textContent, WS, API C)
├── tests/
│   └── test_morpion.c     # Tests unitaires C (8 alignements, nul, cases libres, IA)
├── Dockerfile             # Image Docker Linux (gcc + compilation C -O2 + serveur Python)
├── .dockerignore          # Exclusions du contexte de build Docker
├── .gitignore             # Exclusions Git (binaires locaux, caches, .env, etc.)
├── requirements.txt       # Dépendances Python (aucune dépendance externe requise)
├── Makefile               # Compilation C (-Wall -Wextra -Werror -pedantic -O2) et tests
└── README.md              # Documentation et guide de déploiement
```

---

## Sécurité du mode multijoueur en ligne

- **Zero Trust côté serveur :** Le client envoie uniquement le numéro de case (`1..9`), jamais l'état de la grille ni son symbole. Le serveur génère un identifiant secret par joueur à l'entrée dans la salle et vérifie l'appartenance, le tour de jeu et la case libre avant de faire valider le coup par un processus C `morpion_bridge` isolé et borné par un timeout de `1.5s`.
- **Codes de salle sécurisés :** Codes aléatoires cryptographiques (`secrets`) de **6 caractères alphanumériques** sans caractères ambigus (`0/O`, `1/I`).
- **Protection anti brute-force & anti-spam :** Limitation à 5 tentatives de code erronées par minute, limitation à 5 événements WebSocket par seconde, rejet et journalisation des tentatives d'accès d'un 3e client sur une salle pleine (2 joueurs max).
- **Protection anti-DoS & mémoire :** Plafond de 100 salles actives simultanées, plafond de salles par IP, limitation de taille des trames HTTP/WebSocket et purge automatique après **15 minutes** d'inactivité ou **30 secondes** après déconnexion des joueurs.
- **Protection XSS :** Assainissement strict des pseudos côté serveur (2 à 20 caractères alphanumériques/espaces, repli sur `Joueur 1` / `Joueur 2`) et affichage exclusif via `textContent` côté front-end.

---

## Compilation locale du backend C

### Sous Windows PowerShell (avec Dev-C++ / MinGW64)

```powershell
$gcc = "C:\Program Files (x86)\Dev-Cpp\MinGW64\bin\gcc.exe"

# 1. Version console classique
& $gcc -std=c99 -Wall -Wextra -Werror -pedantic -O2 -Iinclude src/main.c src/morpion.c -o morpion.exe

# 2. Passerelle requise pour l'interface web
& $gcc -std=c99 -Wall -Wextra -Werror -pedantic -O2 -Iinclude src/bridge.c src/morpion.c -o morpion_bridge.exe

# 3. Tests unitaires
& $gcc -std=c99 -Wall -Wextra -Werror -pedantic -O2 -Iinclude tests/test_morpion.c src/morpion.c -o test_morpion.exe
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
python server/app.py --open
```

Le serveur **Tic-Tac-Toes By Slmn** écoute sur `0.0.0.0:8000` (ou sur `$PORT` si la variable d'environnement est définie) et est accessible sur `http://127.0.0.1:8000`.

Pour la version console ou les tests unitaires :

```powershell
.\morpion.exe
.\test_morpion.exe
```

---

## Déploiement gratuit sur Render via GitHub (Docker)

1. Connectez-vous sur [Render](https://render.com) et cliquez sur **New +** > **Web Service**.
2. Sélectionnez votre dépôt GitHub.
3. Renseignez les paramètres suivants :
   - **Name** : `tic-tac-toes-by-slmn` (ou le nom de votre choix)
   - **Language / Environment** : `Docker` (détecté automatiquement via le `Dockerfile`)
   - **Branch** : `main`
   - **Dockerfile Path** : `./Dockerfile`
   - **Docker Build Context Directory** : `.`
   - **Docker Command** : *(laisser vide — le `CMD` du `Dockerfile` lance `python server/app.py`)*
   - **Instance Type** : `Free`
   - **Health Check Path** *(optionnel)* : `/healthz`
   - **Environment Variables** : aucune variable manuelle requise (`Render` injecte automatiquement `PORT`).
4. Cliquez sur **Deploy Web Service**.

Render construira l'image Linux définie dans le `Dockerfile` (installation de `gcc`, compilation de `morpion_bridge` et `morpion` avec `-Wall -Wextra -Werror -pedantic -O2`, exécution des tests unitaires C), puis démarrera le serveur sur `0.0.0.0:$PORT`.
