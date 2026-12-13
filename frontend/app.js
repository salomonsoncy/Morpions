(() => {
  "use strict";

  const MODE_PVP = 1;
  const MODE_CPU = 2;
  const MODE_ONLINE = 3;
  const ROOM_CODE_LENGTH = 6;
  const BRAND_NAME = "Tic-Tac-Toes By Slmn";

  const DIFFICULTY_LABELS = {
    easy: "Facile",
    medium: "Moyen",
    hard: "Difficile"
  };

  const elements = {
    engineStatus: document.getElementById("engine-status"),
    welcomeScreen: document.getElementById("welcome-screen"),
    cpuMenuScreen: document.getElementById("cpu-menu-screen"),
    onlineMenuScreen: document.getElementById("online-menu-screen"),
    lobbyScreen: document.getElementById("lobby-screen"),
    gameScreen: document.getElementById("game-screen"),

    btnModePvp: document.getElementById("btn-mode-pvp"),
    btnModeCpu: document.getElementById("btn-mode-cpu"),
    btnModeOnline: document.getElementById("btn-mode-online"),

    btnStartCpu: document.getElementById("btn-start-cpu"),
    btnCpuBack: document.getElementById("btn-cpu-back"),
    cpuDifficultyBar: document.getElementById("cpu-difficulty-bar"),
    aiDiffBadge: document.getElementById("ai-diff-badge"),

    inputPlayerName: document.getElementById("input-player-name"),
    inputRoomCode: document.getElementById("input-room-code"),
    btnCreateRoom: document.getElementById("btn-create-room"),
    formJoinRoom: document.getElementById("form-join-room"),
    btnJoinRoom: document.getElementById("btn-join-room"),
    btnOnlineBack: document.getElementById("btn-online-back"),
    onlineErrorBanner: document.getElementById("online-error-banner"),

    lobbyRoomCode: document.getElementById("lobby-room-code"),
    lobbyShareMessage: document.getElementById("lobby-share-message"),
    btnCopyCode: document.getElementById("btn-copy-code"),
    btnCopyLink: document.getElementById("btn-copy-link"),
    btnCopyInvite: document.getElementById("btn-copy-invite"),
    btnLobbyCancel: document.getElementById("btn-lobby-cancel"),

    scoreCardX: document.getElementById("score-card-x"),
    scoreCardO: document.getElementById("score-card-o"),
    scoreX: document.getElementById("score-x"),
    scoreO: document.getElementById("score-o"),
    scoreDraws: document.getElementById("score-draws"),
    scoreLabelX: document.getElementById("score-label-x"),
    scoreLabelO: document.getElementById("score-label-o"),
    turnChip: document.getElementById("turn-chip"),
    turnText: document.getElementById("turn-text"),
    activeModeLabel: document.getElementById("active-mode-label"),
    feedbackBanner: document.getElementById("feedback-banner"),
    board: document.getElementById("board"),
    winStrike: document.getElementById("win-strike"),
    winStrikeLine: document.getElementById("win-strike-line"),
    endgameBanner: document.getElementById("endgame-banner"),
    endgameKicker: document.getElementById("endgame-kicker"),
    endgameTitle: document.getElementById("endgame-title"),
    btnReplay: document.getElementById("btn-replay"),
    btnEndChangeMode: document.getElementById("btn-end-change-mode"),
    btnNewGame: document.getElementById("btn-new-game"),
    btnChangeMode: document.getElementById("btn-change-mode"),
    btnResetScores: document.getElementById("btn-reset-scores")
  };

  let activeMode = MODE_PVP;
  let selectedCpuDifficulty = "medium";
  let currentState = null;
  let previousGrid = Array(9).fill(" ");
  let isBusy = false;
  let cpuAnimationTimer = null;

  /* Etat du mode multijoueur en ligne */
  let ws = null;
  let wsKeepAliveTimer = null;
  let mySymbol = null;
  let currentRoomCode = null;
  let opponentLeft = false;
  let connectionLost = false;

  function sanitizeClientName(rawName) {
    if (typeof rawName !== "string") {
      return "";
    }
    return rawName
      .slice(0, 200)
      .replace(/<[^>]*>/g, "")
      .replace(/[^\p{L}\p{N} ]/gu, " ")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 20)
      .trim();
  }

  function createSymbolSvg(symbol, animate) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 100 100");
    svg.classList.add("symbol-svg");
    if (animate) {
      svg.classList.add("pop-in", "animate-draw");
    }

    if (symbol === "X") {
      svg.classList.add("symbol-x");
      const l1 = document.createElementNS(ns, "line");
      l1.setAttribute("x1", "22");
      l1.setAttribute("y1", "22");
      l1.setAttribute("x2", "78");
      l1.setAttribute("y2", "78");

      const l2 = document.createElementNS(ns, "line");
      l2.setAttribute("x1", "78");
      l2.setAttribute("y1", "22");
      l2.setAttribute("x2", "22");
      l2.setAttribute("y2", "78");

      svg.appendChild(l1);
      svg.appendChild(l2);
    } else if (symbol === "O") {
      svg.classList.add("symbol-o");
      const circle = document.createElementNS(ns, "circle");
      circle.setAttribute("cx", "50");
      circle.setAttribute("cy", "50");
      circle.setAttribute("r", "30");
      svg.appendChild(circle);
    }

    return svg;
  }

  function buildBoardCells() {
    elements.board.replaceChildren();
    for (let cell = 1; cell <= 9; cell += 1) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cell";
      btn.dataset.cell = String(cell);
      btn.setAttribute("role", "gridcell");
      btn.setAttribute("aria-label", `Case ${cell}`);
      btn.addEventListener("click", () => handleCellClick(cell));
      elements.board.appendChild(btn);
    }
  }

  function hideAllScreens() {
    elements.welcomeScreen.classList.add("hidden");
    elements.cpuMenuScreen.classList.add("hidden");
    elements.onlineMenuScreen.classList.add("hidden");
    elements.lobbyScreen.classList.add("hidden");
    elements.gameScreen.classList.add("hidden");
  }

  function setSelectedDifficulty(difficulty) {
    if (!Object.prototype.hasOwnProperty.call(DIFFICULTY_LABELS, difficulty)) {
      return;
    }
    selectedCpuDifficulty = difficulty;
    document.querySelectorAll(".difficulty-card").forEach((card) => {
      const match = card.dataset.difficulty === difficulty;
      card.classList.toggle("is-selected", match);
      card.setAttribute("aria-pressed", match ? "true" : "false");
    });
    document.querySelectorAll(".cpu-diff-btn").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.difficulty === difficulty);
    });
  }

  function showCpuMenuScreen() {
    clearError();
    setSelectedDifficulty(selectedCpuDifficulty);
    hideAllScreens();
    elements.cpuMenuScreen.classList.remove("hidden");
  }

  function showWelcomeScreen() {
    if (cpuAnimationTimer !== null) {
      clearTimeout(cpuAnimationTimer);
      cpuAnimationTimer = null;
    }
    leaveOnlineSession();
    isBusy = false;
    clearError();
    clearOnlineError();
    hideAllScreens();
    elements.welcomeScreen.classList.remove("hidden");
  }

  function showOnlineMenuScreen() {
    clearOnlineError();
    hideAllScreens();
    elements.onlineMenuScreen.classList.remove("hidden");
  }

  function showLobbyScreen(roomCode) {
    clearOnlineError();
    elements.lobbyRoomCode.textContent = roomCode;
    elements.lobbyShareMessage.textContent = `Rejoins ma partie sur ${BRAND_NAME} ! (Code : ${roomCode})`;
    hideAllScreens();
    elements.lobbyScreen.classList.remove("hidden");
  }

  function showGameScreen() {
    hideAllScreens();
    elements.gameScreen.classList.remove("hidden");
  }

  async function apiRequest(endpoint, method = "GET", payload = null) {
    const options = {
      method,
      headers: { "Content-Type": "application/json" }
    };
    if (payload !== null) {
      options.body = JSON.stringify(payload);
    }

    const response = await fetch(endpoint, options);
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || "Erreur de communication avec le moteur C.");
    }
    setEngineOnline(true);
    return data;
  }

  function setEngineOnline(online) {
    const labelEl = elements.engineStatus.querySelector("span:last-child");
    if (online) {
      elements.engineStatus.classList.remove("offline");
      if (labelEl) labelEl.textContent = "Moteur C connecté";
    } else {
      elements.engineStatus.classList.add("offline");
      if (labelEl) labelEl.textContent = "Moteur C hors ligne";
    }
  }

  function showError(message) {
    elements.feedbackBanner.textContent = message;
    elements.feedbackBanner.classList.remove("hidden");
  }

  function clearError() {
    elements.feedbackBanner.textContent = "";
    elements.feedbackBanner.classList.add("hidden");
  }

  function showOnlineError(message) {
    elements.onlineErrorBanner.textContent = message;
    elements.onlineErrorBanner.classList.remove("hidden");
  }

  function clearOnlineError() {
    elements.onlineErrorBanner.textContent = "";
    elements.onlineErrorBanner.classList.add("hidden");
  }

  function updateScores(scores) {
    if (!scores) return;
    elements.scoreX.textContent = String(scores.X ?? 0);
    elements.scoreO.textContent = String(scores.O ?? 0);
    elements.scoreDraws.textContent = String(scores.draws ?? 0);
  }

  function cellCenter(cellNumber) {
    const index = cellNumber - 1;
    const row = Math.floor(index / 3);
    const col = index % 3;
    return {
      x: col * 100 + 50,
      y: row * 100 + 50
    };
  }

  function renderWinningStrike(winningLine) {
    if (!winningLine || winningLine.length !== 3) {
      elements.winStrike.classList.add("hidden");
      elements.winStrikeLine.setAttribute("x1", "0");
      elements.winStrikeLine.setAttribute("y1", "0");
      elements.winStrikeLine.setAttribute("x2", "0");
      elements.winStrikeLine.setAttribute("y2", "0");
      return;
    }

    const start = cellCenter(winningLine[0]);
    const end = cellCenter(winningLine[2]);

    elements.winStrikeLine.setAttribute("x1", String(start.x));
    elements.winStrikeLine.setAttribute("y1", String(start.y));
    elements.winStrikeLine.setAttribute("x2", String(end.x));
    elements.winStrikeLine.setAttribute("y2", String(end.y));

    elements.winStrike.classList.add("hidden");
    void elements.winStrike.getBoundingClientRect();
    elements.winStrike.classList.remove("hidden");
  }

  function renderBoard(state, overrideGrid = null, forceThinking = false) {
    const grid = overrideGrid || state.grid;
    const isOnline = activeMode === MODE_ONLINE;
    const isDisconnected = isOnline && (opponentLeft || connectionLost);
    const isMyTurn = !isOnline || (state.currentPlayer === mySymbol && !isDisconnected);
    const isPlaying = state.status === "playing" && !forceThinking && !isBusy && isMyTurn && !isDisconnected;
    const winSet = new Set(state.status === "won" && !forceThinking ? state.winningLine : []);

    const cells = elements.board.querySelectorAll(".cell");
    cells.forEach((btn, idx) => {
      const value = grid[idx];
      const cellNum = idx + 1;
      const isOccupied = value === "X" || value === "O";
      const isNewMove = isOccupied && previousGrid[idx] !== value;

      btn.replaceChildren();
      btn.className = "cell";
      btn.disabled = isOccupied || !isPlaying;

      if (isOccupied) {
        btn.classList.add("is-occupied");
        btn.appendChild(createSymbolSvg(value, isNewMove));
        btn.setAttribute("aria-label", `Case ${cellNum} : ${value}`);
      } else {
        btn.setAttribute("aria-label", `Case ${cellNum} : libre`);
        if (isPlaying) {
          btn.classList.add("is-playable", state.currentPlayer === "X" ? "hover-x" : "hover-o");
          const ghost = document.createElement("span");
          ghost.className = "cell-ghost";
          ghost.appendChild(createSymbolSvg(state.currentPlayer, false));
          btn.appendChild(ghost);
        } else if (state.status === "playing" && (!isMyTurn || isDisconnected)) {
          btn.classList.add("is-locked");
        }
      }

      if (winSet.size === 3 && !forceThinking) {
        if (winSet.has(cellNum)) {
          btn.classList.add("is-winner");
        } else {
          btn.classList.add("is-dimmed");
        }
      }
    });

    previousGrid = [...grid];
  }

  function updateControlsVisibility(state) {
    const isOnline = activeMode === MODE_ONLINE;
    const isCpu = !isOnline && state && state.mode === MODE_CPU;
    elements.btnNewGame.classList.toggle("hidden", isOnline);
    elements.btnResetScores.classList.toggle("hidden", isOnline);
    elements.cpuDifficultyBar.classList.toggle("hidden", !isCpu);
    elements.btnChangeMode.textContent = isOnline ? "Quitter la salle" : "Changer de mode";
  }

  function renderStatusAndEndgame(state, forceThinking = false) {
    const isOnline = activeMode === MODE_ONLINE;
    const isCpuMode = !isOnline && state.mode === MODE_CPU;
    const activeDiff =
      isCpuMode && Object.prototype.hasOwnProperty.call(DIFFICULTY_LABELS, state.difficulty)
        ? state.difficulty
        : selectedCpuDifficulty;
    const diffLabel = DIFFICULTY_LABELS[activeDiff] || "Moyen";

    updateControlsVisibility(state);

    if (isCpuMode) {
      setSelectedDifficulty(activeDiff);
      elements.aiDiffBadge.textContent = diffLabel;
      elements.aiDiffBadge.className = `ai-diff-badge is-${activeDiff}`;
    } else {
      elements.aiDiffBadge.className = "ai-diff-badge hidden";
    }

    if (isOnline && state.players) {
      const nameX = state.players.X || "Joueur 1";
      const nameO = state.players.O || "Joueur 2";
      elements.activeModeLabel.textContent = `En ligne · Salle ${state.code}`;
      elements.scoreLabelX.textContent = mySymbol === "X" ? `${nameX} (Vous · X)` : `${nameX} (X)`;
      elements.scoreLabelO.textContent = mySymbol === "O" ? `${nameO} (Vous · O)` : `${nameO} (O)`;
    } else {
      elements.activeModeLabel.textContent = isCpuMode
        ? `Contre l'IA · ${diffLabel}`
        : "Mode 2 Joueurs";
      elements.scoreLabelX.textContent = "Joueur X";
      elements.scoreLabelO.textContent = isCpuMode ? "Ordinateur (O)" : "Joueur O";
    }

    elements.scoreCardX.classList.remove("active-turn-x");
    elements.scoreCardO.classList.remove("active-turn-o");

    if (forceThinking) {
      elements.turnChip.textContent = "O";
      elements.turnChip.className = "turn-chip is-o";
      elements.turnText.textContent = "L'ordinateur réfléchit...";
      elements.scoreCardO.classList.add("active-turn-o");
      elements.endgameBanner.classList.add("hidden");
      renderWinningStrike([]);
      return;
    }

    if (isOnline && (opponentLeft || connectionLost)) {
      elements.turnChip.textContent = "!";
      elements.turnChip.className = "turn-chip is-done";
      elements.turnText.textContent = connectionLost
        ? "Connexion interrompue"
        : "Adversaire déconnecté";
      elements.endgameBanner.classList.remove("hidden");
      elements.endgameBanner.classList.add("is-draw");
      elements.endgameKicker.textContent = "Session terminée";
      elements.endgameTitle.textContent = connectionLost
        ? "La connexion au serveur a été interrompue."
        : "Votre adversaire a quitté la partie.";
      elements.btnReplay.classList.add("hidden");
      elements.btnReplay.disabled = true;
      elements.btnEndChangeMode.textContent = "Retour à l'accueil";
      return;
    }

    elements.btnReplay.classList.remove("hidden");
    elements.btnReplay.disabled = false;
    elements.btnReplay.textContent = isOnline ? "Rejouer (Revanche)" : "Rejouer";
    elements.btnEndChangeMode.textContent = isOnline ? "Quitter la salle" : "Changer de mode";

    if (state.status === "playing") {
      const player = state.currentPlayer;
      elements.turnChip.textContent = player;
      elements.turnChip.className = `turn-chip ${player === "X" ? "is-x" : "is-o"}`;

      if (isOnline && state.players) {
        if (player === mySymbol) {
          elements.turnText.textContent = `C'est votre tour (${player})`;
        } else {
          const oppName = state.players[player] || `Joueur ${player}`;
          elements.turnText.textContent = `Tour de ${oppName} (${player})...`;
        }
      } else if (isCpuMode && player === "O") {
        elements.turnText.textContent = "Tour de l'ordinateur (O)";
      } else {
        elements.turnText.textContent = `Tour du joueur ${player}`;
      }

      if (player === "X") {
        elements.scoreCardX.classList.add("active-turn-x");
      } else {
        elements.scoreCardO.classList.add("active-turn-o");
      }

      elements.endgameBanner.classList.add("hidden");
      renderWinningStrike([]);
      return;
    }

    elements.turnChip.textContent = state.status === "won" ? state.winner : "=";
    elements.turnChip.className = "turn-chip is-done";

    if (state.status === "won") {
      let winnerText = `Victoire du joueur ${state.winner} !`;
      if (isOnline && state.players) {
        const winName = state.players[state.winner] || `Joueur ${state.winner}`;
        winnerText =
          state.winner === mySymbol
            ? `Vous avez gagné (${winName}) !`
            : `Victoire de ${winName} (${state.winner}) !`;
      } else if (isCpuMode && state.winner === "O") {
        winnerText = "Victoire de l'ordinateur (O) !";
      }

      elements.turnText.textContent = winnerText;
      elements.endgameKicker.textContent = "Alignement gagnant";
      elements.endgameTitle.textContent = winnerText;
      elements.endgameBanner.classList.remove("hidden", "is-draw");
      renderWinningStrike(state.winningLine);
    } else {
      elements.turnText.textContent = "Match nul !";
      elements.endgameKicker.textContent = "Grille complète";
      elements.endgameTitle.textContent = "Match nul ! Aucun gagnant.";
      elements.endgameBanner.classList.remove("hidden");
      elements.endgameBanner.classList.add("is-draw");
      renderWinningStrike([]);
    }
  }

  function renderFullState(state) {
    currentState = state;
    updateScores(state.scores);
    renderBoard(state);
    renderStatusAndEndgame(state);
  }

  /* ======================================================================
     Modes locaux (HTTP REST)
     ====================================================================== */
  async function startLocalGame(mode, difficulty = selectedCpuDifficulty) {
    if (cpuAnimationTimer !== null) {
      clearTimeout(cpuAnimationTimer);
      cpuAnimationTimer = null;
    }

    leaveOnlineSession();
    activeMode = mode;
    if (mode === MODE_CPU) {
      setSelectedDifficulty(difficulty);
    }
    isBusy = true;
    clearError();
    try {
      previousGrid = Array(9).fill(" ");
      const body = mode === MODE_CPU ? { mode, difficulty: selectedCpuDifficulty } : { mode };
      const state = await apiRequest("/api/new-game", "POST", body);
      isBusy = false;
      showGameScreen();
      renderFullState(state);
    } catch (err) {
      isBusy = false;
      setEngineOnline(false);
      showError(err.message);
    }
  }

  async function handleLocalCellClick(cell) {
    if (isBusy || !currentState || currentState.status !== "playing") {
      return;
    }

    clearError();
    isBusy = true;

    try {
      const nextState = await apiRequest("/api/move", "POST", { cell });

      if (nextState.mode === MODE_CPU && nextState.computerMove !== null) {
        const intermediateGrid = [...nextState.grid];
        intermediateGrid[nextState.computerMove - 1] = " ";

        currentState = nextState;
        renderBoard(nextState, intermediateGrid, true);
        renderStatusAndEndgame(nextState, true);

        cpuAnimationTimer = setTimeout(() => {
          cpuAnimationTimer = null;
          isBusy = false;
          renderFullState(nextState);
        }, 240);
      } else {
        isBusy = false;
        renderFullState(nextState);
      }
    } catch (err) {
      isBusy = false;
      if (err.message.includes("Failed to fetch")) {
        setEngineOnline(false);
      }
      showError(err.message);
      if (currentState) {
        renderBoard(currentState);
      }
    }
  }

  async function handleResetScores() {
    if (isBusy || activeMode === MODE_ONLINE) return;
    clearError();
    try {
      const state = await apiRequest("/api/reset-scores", "POST", {});
      updateScores(state.scores);
    } catch (err) {
      showError(err.message);
    }
  }

  /* ======================================================================
     Mode en ligne (WebSockets + validation C côté serveur)
     ====================================================================== */
  function ensureWebSocket() {
    if (ws && ws.readyState === WebSocket.OPEN) {
      return Promise.resolve(ws);
    }

    if (ws && ws.readyState === WebSocket.CONNECTING) {
      return new Promise((resolve, reject) => {
        ws.addEventListener("open", () => resolve(ws), { once: true });
        ws.addEventListener("error", () => reject(new Error("Connexion WebSocket impossible.")), { once: true });
      });
    }

    return new Promise((resolve, reject) => {
      const wsProto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const wsUrl = `${wsProto}//${window.location.host}/ws`;
      const socket = new WebSocket(wsUrl);
      ws = socket;

      let settled = false;

      socket.addEventListener("open", () => {
        settled = true;
        setEngineOnline(true);
        startClientKeepAlive();
        resolve(socket);
      });

      socket.addEventListener("message", (event) => {
        handleWsMessage(event.data);
      });

      socket.addEventListener("error", () => {
        if (!settled) {
          settled = true;
          reject(new Error("Impossible de joindre le serveur WebSocket."));
        }
      });

      socket.addEventListener("close", () => {
        stopClientKeepAlive();
        if (ws === socket) {
          ws = null;
        }
        if (activeMode === MODE_ONLINE && currentRoomCode && !opponentLeft) {
          isBusy = false;
          if (!elements.lobbyScreen.classList.contains("hidden")) {
            leaveOnlineSession();
            showOnlineMenuScreen();
            showOnlineError("La connexion avec le serveur a été interrompue.");
          } else if (!elements.gameScreen.classList.contains("hidden")) {
            connectionLost = true;
            showError("Connexion perdue avec le serveur. Veuillez retourner à l'accueil.");
            if (currentState) {
              renderFullState(currentState);
            }
          }
        }
      });
    });
  }

  function startClientKeepAlive() {
    stopClientKeepAlive();
    wsKeepAliveTimer = setInterval(() => {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "ping" }));
      }
    }, 25000);
  }

  function stopClientKeepAlive() {
    if (wsKeepAliveTimer !== null) {
      clearInterval(wsKeepAliveTimer);
      wsKeepAliveTimer = null;
    }
  }

  function sendWs(payload) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  function leaveOnlineSession() {
    stopClientKeepAlive();
    const activeSocket = ws;
    ws = null;
    mySymbol = null;
    currentRoomCode = null;
    opponentLeft = false;
    connectionLost = false;
    if (activeSocket) {
      try {
        if (activeSocket.readyState === WebSocket.OPEN) {
          activeSocket.send(JSON.stringify({ type: "leave_room" }));
          activeSocket.close(1000, "Quitter");
        } else if (activeSocket.readyState === WebSocket.CONNECTING) {
          activeSocket.close(1000, "Annule");
        }
      } catch {
        /* Fermeture silencieuse sans erreur console */
      }
    }
  }

  function handleWsMessage(rawText) {
    let msg;
    try {
      msg = JSON.parse(rawText);
    } catch {
      return;
    }

    if (!msg || typeof msg !== "object") {
      return;
    }

    if (msg.type === "pong" || msg.type === "left_room") {
      return;
    }

    if (msg.type === "error") {
      isBusy = false;
      elements.btnReplay.disabled = false;
      const errMsg = typeof msg.message === "string" ? msg.message : "Une erreur est survenue.";
      if (!elements.onlineMenuScreen.classList.contains("hidden")) {
        showOnlineError(errMsg);
      } else {
        showError(errMsg);
        if (currentState) {
          renderBoard(currentState);
        }
      }
      return;
    }

    if (msg.type === "room_created") {
      activeMode = MODE_ONLINE;
      mySymbol = msg.symbol;
      currentRoomCode = msg.roomCode;
      opponentLeft = false;
      connectionLost = false;
      previousGrid = Array(9).fill(" ");
      currentState = msg.room;
      showLobbyScreen(msg.roomCode);
      return;
    }

    if (msg.type === "room_joined") {
      activeMode = MODE_ONLINE;
      mySymbol = msg.symbol;
      currentRoomCode = msg.roomCode;
      opponentLeft = false;
      connectionLost = false;
      previousGrid = Array(9).fill(" ");
      return;
    }

    if (msg.type === "room_state") {
      const room = msg.room;
      const isNewRound =
        !currentState ||
        (currentState.status !== "playing" && room.status === "playing") ||
        room.grid.every((cell) => cell === " ");

      if (isNewRound) {
        previousGrid = Array(9).fill(" ");
      }

      isBusy = false;
      opponentLeft = false;
      connectionLost = false;
      clearError();
      activeMode = MODE_ONLINE;
      currentRoomCode = room.code;
      showGameScreen();
      renderFullState(room);
      return;
    }

    if (msg.type === "opponent_left") {
      isBusy = false;
      opponentLeft = true;
      showError(typeof msg.message === "string" ? msg.message : "Votre adversaire a quitté la partie.");
      if (currentState) {
        renderFullState(currentState);
      }
    }
  }

  async function handleCreateRoom() {
    clearOnlineError();
    const playerName = sanitizeClientName(elements.inputPlayerName.value);
    elements.inputPlayerName.value = playerName;
    try {
      await ensureWebSocket();
      sendWs({
        type: "create_room",
        name: playerName
      });
    } catch (err) {
      showOnlineError(err.message);
    }
  }

  async function handleJoinRoom(event) {
    event.preventDefault();
    clearOnlineError();
    const code = elements.inputRoomCode.value.trim().toUpperCase();
    if (code.length !== ROOM_CODE_LENGTH) {
      showOnlineError(`Veuillez saisir un code de salle à ${ROOM_CODE_LENGTH} caractères.`);
      elements.inputRoomCode.focus();
      return;
    }

    const playerName = sanitizeClientName(elements.inputPlayerName.value);
    elements.inputPlayerName.value = playerName;

    try {
      await ensureWebSocket();
      sendWs({
        type: "join_room",
        code,
        name: playerName
      });
    } catch (err) {
      showOnlineError(err.message);
    }
  }

  async function copyWithFeedback(button, textToCopy, successLabel) {
    const originalLabel = button.textContent;
    try {
      await navigator.clipboard.writeText(textToCopy);
      button.textContent = successLabel;
      setTimeout(() => {
        button.textContent = originalLabel;
      }, 1800);
    } catch {
      showOnlineError("Copie automatique bloquée par le navigateur.");
    }
  }

  function handleCellClick(cell) {
    if (activeMode === MODE_ONLINE) {
      if (isBusy || !currentState || currentState.status !== "playing" || opponentLeft || connectionLost) {
        return;
      }
      if (currentState.currentPlayer !== mySymbol) {
        return;
      }
      clearError();
      isBusy = true;
      if (!sendWs({ type: "move", cell })) {
        isBusy = false;
        connectionLost = true;
        showError("Connexion perdue avec le serveur. Veuillez retourner à l'accueil.");
        renderFullState(currentState);
      }
      return;
    }

    handleLocalCellClick(cell);
  }

  async function init() {
    buildBoardCells();

    elements.btnModePvp.addEventListener("click", () => startLocalGame(MODE_PVP));
    elements.btnModeCpu.addEventListener("click", showCpuMenuScreen);
    elements.btnModeOnline.addEventListener("click", showOnlineMenuScreen);

    document.querySelectorAll(".difficulty-card").forEach((card) => {
      card.addEventListener("click", () => {
        setSelectedDifficulty(card.dataset.difficulty);
      });
    });
    elements.btnStartCpu.addEventListener("click", () => {
      startLocalGame(MODE_CPU, selectedCpuDifficulty);
    });
    elements.btnCpuBack.addEventListener("click", showWelcomeScreen);

    document.querySelectorAll(".cpu-diff-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const chosen = btn.dataset.difficulty;
        if (chosen && activeMode === MODE_CPU) {
          startLocalGame(MODE_CPU, chosen);
        }
      });
    });

    elements.btnCreateRoom.addEventListener("click", handleCreateRoom);
    elements.formJoinRoom.addEventListener("submit", handleJoinRoom);
    elements.inputRoomCode.addEventListener("input", () => {
      elements.inputRoomCode.value = elements.inputRoomCode.value
        .toUpperCase()
        .replace(/[^A-Z0-9]/g, "")
        .slice(0, ROOM_CODE_LENGTH);
    });
    elements.btnOnlineBack.addEventListener("click", showWelcomeScreen);

    elements.btnCopyCode.addEventListener("click", () => {
      if (currentRoomCode) {
        copyWithFeedback(elements.btnCopyCode, currentRoomCode, "Code copié !");
      }
    });
    elements.btnCopyLink.addEventListener("click", () => {
      if (currentRoomCode) {
        const inviteUrl = `${window.location.origin}/?room=${encodeURIComponent(currentRoomCode)}`;
        copyWithFeedback(elements.btnCopyLink, inviteUrl, "Lien copié !");
      }
    });
    elements.btnCopyInvite.addEventListener("click", () => {
      if (currentRoomCode) {
        const inviteUrl = `${window.location.origin}/?room=${encodeURIComponent(currentRoomCode)}`;
        const message = `Rejoins ma partie sur ${BRAND_NAME} ! Code : ${currentRoomCode} — ${inviteUrl}`;
        copyWithFeedback(elements.btnCopyInvite, message, "Invitation copiée !");
      }
    });
    elements.btnLobbyCancel.addEventListener("click", showWelcomeScreen);

    elements.btnNewGame.addEventListener("click", () => {
      if (activeMode !== MODE_ONLINE) {
        startLocalGame(currentState ? currentState.mode : MODE_PVP);
      }
    });
    elements.btnReplay.addEventListener("click", () => {
      if (activeMode === MODE_ONLINE) {
        if (!isBusy && !opponentLeft && !connectionLost) {
          clearError();
          isBusy = true;
          elements.btnReplay.disabled = true;
          if (!sendWs({ type: "rematch" })) {
            isBusy = false;
            elements.btnReplay.disabled = false;
            connectionLost = true;
            if (currentState) {
              renderFullState(currentState);
            }
          }
        }
      } else {
        startLocalGame(currentState ? currentState.mode : MODE_PVP);
      }
    });
    elements.btnChangeMode.addEventListener("click", showWelcomeScreen);
    elements.btnEndChangeMode.addEventListener("click", showWelcomeScreen);
    elements.btnResetScores.addEventListener("click", handleResetScores);

    window.addEventListener("pagehide", () => {
      leaveOnlineSession();
    });

    /* Pré-remplissage si l'utilisateur ouvre un lien d'invitation ?room=XXXXXX */
    const params = new URLSearchParams(window.location.search);
    const roomParam = (params.get("room") || "").trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (roomParam) {
      elements.inputRoomCode.value = roomParam.slice(0, ROOM_CODE_LENGTH);
      showOnlineMenuScreen();
    }

    try {
      const state = await apiRequest("/api/state", "GET");
      currentState = state;
      updateScores(state.scores);
    } catch {
      setEngineOnline(false);
    }
  }

  init();
})();
