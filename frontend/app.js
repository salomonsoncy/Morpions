(() => {
  "use strict";

  const MODE_PVP = 1;
  const MODE_CPU = 2;

  const elements = {
    engineStatus: document.getElementById("engine-status"),
    welcomeScreen: document.getElementById("welcome-screen"),
    gameScreen: document.getElementById("game-screen"),
    btnModePvp: document.getElementById("btn-mode-pvp"),
    btnModeCpu: document.getElementById("btn-mode-cpu"),
    scoreCardX: document.getElementById("score-card-x"),
    scoreCardO: document.getElementById("score-card-o"),
    scoreX: document.getElementById("score-x"),
    scoreO: document.getElementById("score-o"),
    scoreDraws: document.getElementById("score-draws"),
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

  let currentState = null;
  let previousGrid = Array(9).fill(" ");
  let isBusy = false;
  let cpuAnimationTimer = null;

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
    elements.board.innerHTML = "";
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
    if (online) {
      elements.engineStatus.classList.remove("offline");
      elements.engineStatus.querySelector("span:last-child").textContent = "Moteur C connecté";
    } else {
      elements.engineStatus.classList.add("offline");
      elements.engineStatus.querySelector("span:last-child").textContent = "Moteur C hors ligne";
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
      return;
    }

    const start = cellCenter(winningLine[0]);
    const end = cellCenter(winningLine[2]);

    elements.winStrikeLine.setAttribute("x1", String(start.x));
    elements.winStrikeLine.setAttribute("y1", String(start.y));
    elements.winStrikeLine.setAttribute("x2", String(end.x));
    elements.winStrikeLine.setAttribute("y2", String(end.y));

    /* Force le redéclenchement de l'animation SVG */
    elements.winStrike.classList.add("hidden");
    void elements.winStrike.getBoundingClientRect();
    elements.winStrike.classList.remove("hidden");
  }

  function renderBoard(state, overrideGrid = null, forceThinking = false) {
    const grid = overrideGrid || state.grid;
    const isPlaying = state.status === "playing" && !forceThinking && !isBusy;
    const winSet = new Set(state.status === "won" && !forceThinking ? state.winningLine : []);

    const cells = elements.board.querySelectorAll(".cell");
    cells.forEach((btn, idx) => {
      const value = grid[idx];
      const cellNum = idx + 1;
      const isOccupied = value === "X" || value === "O";
      const isNewMove = isOccupied && previousGrid[idx] !== value;

      btn.innerHTML = "";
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

  function renderStatusAndEndgame(state, forceThinking = false) {
    const isCpuMode = state.mode === MODE_CPU;

    elements.activeModeLabel.textContent = isCpuMode
      ? "Mode Contre l'ordinateur"
      : "Mode 2 Joueurs";
    elements.scoreLabelO.textContent = isCpuMode ? "Ordinateur (O)" : "Joueur O";

    elements.scoreCardX.classList.remove("active-turn-x");
    elements.scoreCardO.classList.remove("active-turn-o");

    if (forceThinking) {
      elements.turnChip.textContent = "O";
      elements.turnChip.className = "turn-chip is-o";
      elements.turnText.textContent = "L'ordinateur réfléchit...";
      elements.scoreCardO.classList.add("active-turn-o");
      elements.endgameBanner.classList.add("hidden");
      elements.winStrike.classList.add("hidden");
      return;
    }

    if (state.status === "playing") {
      const player = state.currentPlayer;
      elements.turnChip.textContent = player;
      elements.turnChip.className = `turn-chip ${player === "X" ? "is-x" : "is-o"}`;

      if (isCpuMode && player === "O") {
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
      elements.winStrike.classList.add("hidden");
      return;
    }

    elements.turnChip.textContent = state.status === "won" ? state.winner : "=";
    elements.turnChip.className = "turn-chip is-done";

    if (state.status === "won") {
      const winnerText =
        isCpuMode && state.winner === "O"
          ? "Victoire de l'ordinateur (O) !"
          : `Victoire du joueur ${state.winner} !`;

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
      elements.winStrike.classList.add("hidden");
    }
  }

  function renderFullState(state) {
    currentState = state;
    updateScores(state.scores);
    renderBoard(state);
    renderStatusAndEndgame(state);
  }

  function showGameScreen() {
    elements.welcomeScreen.classList.add("hidden");
    elements.gameScreen.classList.remove("hidden");
  }

  function showWelcomeScreen() {
    if (cpuAnimationTimer !== null) {
      clearTimeout(cpuAnimationTimer);
      cpuAnimationTimer = null;
    }
    isBusy = false;
    clearError();
    elements.gameScreen.classList.add("hidden");
    elements.welcomeScreen.classList.remove("hidden");
  }

  async function startNewGame(mode) {
    if (cpuAnimationTimer !== null) {
      clearTimeout(cpuAnimationTimer);
      cpuAnimationTimer = null;
    }

    isBusy = true;
    clearError();
    try {
      previousGrid = Array(9).fill(" ");
      const state = await apiRequest("/api/new-game", "POST", { mode });
      isBusy = false;
      showGameScreen();
      renderFullState(state);
    } catch (err) {
      isBusy = false;
      setEngineOnline(false);
      showError(err.message);
    }
  }

  async function handleCellClick(cell) {
    if (isBusy || !currentState || currentState.status !== "playing") {
      return;
    }

    clearError();
    isBusy = true;

    try {
      const nextState = await apiRequest("/api/move", "POST", { cell });

      /* En mode ordinateur, on affiche brièvement le coup humain X avant de révéler la réponse O renvoyée par le C */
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
    if (isBusy) return;
    clearError();
    try {
      const state = await apiRequest("/api/reset-scores", "POST", {});
      updateScores(state.scores);
    } catch (err) {
      showError(err.message);
    }
  }

  async function init() {
    buildBoardCells();

    elements.btnModePvp.addEventListener("click", () => startNewGame(MODE_PVP));
    elements.btnModeCpu.addEventListener("click", () => startNewGame(MODE_CPU));
    elements.btnNewGame.addEventListener("click", () => {
      const mode = currentState ? currentState.mode : MODE_PVP;
      startNewGame(mode);
    });
    elements.btnReplay.addEventListener("click", () => {
      const mode = currentState ? currentState.mode : MODE_PVP;
      startNewGame(mode);
    });
    elements.btnChangeMode.addEventListener("click", showWelcomeScreen);
    elements.btnEndChangeMode.addEventListener("click", showWelcomeScreen);
    elements.btnResetScores.addEventListener("click", handleResetScores);

    try {
      const state = await apiRequest("/api/state", "GET");
      currentState = state;
      updateScores(state.scores);
    } catch (err) {
      setEngineOnline(false);
    }
  }

  init();
})();
