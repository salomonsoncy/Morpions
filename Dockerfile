FROM python:3.12-slim

# Installation de gcc et des outils de compilation C sous Linux
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libc6-dev make \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependances serveur / front-end (bibliotheque standard Python, fichier conserve pour le flux standard)
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copie du code source C, des tests, du serveur et du front-end
COPY include ./include
COPY src ./src
COPY tests ./tests
COPY server ./server
COPY frontend ./frontend
COPY Makefile README.md ./

# Compilation propre du moteur C et verification par les tests unitaires
RUN gcc -std=c99 -Wall -Wextra -Werror -pedantic -O2 -Iinclude src/bridge.c src/morpion.c -o morpion_bridge \
    && gcc -std=c99 -Wall -Wextra -Werror -pedantic -O2 -Iinclude src/main.c src/morpion.c -o morpion \
    && gcc -std=c99 -Wall -Wextra -Werror -pedantic -O2 -Iinclude tests/test_morpion.c src/morpion.c -o test_morpion \
    && ./test_morpion \
    && rm -f test_morpion

# Configuration reseau pour Render (ecoute sur 0.0.0.0 et port dynamique $PORT)
ENV HOST=0.0.0.0
ENV PORT=8000
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["python", "server/app.py"]
