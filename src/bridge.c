#include "morpion.h"

#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define LINE_BUFFER_SIZE 256

typedef enum {
    GAME_PLAYING = 0,
    GAME_WON = 1,
    GAME_DRAW = 2
} GameStatus;

typedef struct {
    char grid[GRID_SIZE][GRID_SIZE];
    char current_player;
    GameMode mode;
    AiDifficulty difficulty;
    GameStatus status;
    char winner;
    int winning_line[3];
    int last_human_move;
    int last_computer_move;
} BridgeState;

static void reset_game(BridgeState *state, GameMode mode, AiDifficulty difficulty) {
    init_grid(state->grid);
    state->current_player = PLAYER_X;
    state->mode = mode;
    state->difficulty = difficulty;
    state->status = GAME_PLAYING;
    state->winner = '\0';
    state->winning_line[0] = 0;
    state->winning_line[1] = 0;
    state->winning_line[2] = 0;
    state->last_human_move = 0;
    state->last_computer_move = 0;
}

static const char *difficulty_to_string(AiDifficulty difficulty) {
    switch (difficulty) {
        case AI_EASY:
            return "easy";
        case AI_HARD:
            return "hard";
        default:
            return "medium";
    }
}

static const char *status_to_string(GameStatus status) {
    switch (status) {
        case GAME_WON:
            return "won";
        case GAME_DRAW:
            return "draw";
        default:
            return "playing";
    }
}

static void print_json_escaped(const char *str) {
    putchar('"');
    while (*str != '\0') {
        unsigned char ch = (unsigned char)*str;
        if (ch == '"' || ch == '\\') {
            putchar('\\');
            putchar(ch);
        } else if (ch < 0x20) {
            printf("\\u%04x", ch);
        } else {
            putchar(ch);
        }
        str++;
    }
    putchar('"');
}

static void print_state_json(const BridgeState *state, bool ok, const char *error_msg) {
    int cell;

    printf("{\"ok\":%s", ok ? "true" : "false");
    printf(",\"mode\":%d", (int)state->mode);
    printf(",\"difficulty\":\"%s\"", difficulty_to_string(state->difficulty));
    printf(",\"currentPlayer\":\"%c\"", state->current_player);
    printf(",\"status\":\"%s\"", status_to_string(state->status));

    if (state->winner != '\0') {
        printf(",\"winner\":\"%c\"", state->winner);
    } else {
        printf(",\"winner\":null");
    }

    if (state->status == GAME_WON) {
        printf(",\"winningLine\":[%d,%d,%d]",
               state->winning_line[0], state->winning_line[1], state->winning_line[2]);
    } else {
        printf(",\"winningLine\":[]");
    }

    if (state->last_human_move > 0) {
        printf(",\"humanMove\":%d", state->last_human_move);
    } else {
        printf(",\"humanMove\":null");
    }

    if (state->last_computer_move > 0) {
        printf(",\"computerMove\":%d", state->last_computer_move);
    } else {
        printf(",\"computerMove\":null");
    }

    printf(",\"grid\":[");
    for (cell = 1; cell <= TOTAL_CELLS; cell++) {
        int row, col;
        cell_to_coords(cell, &row, &col);
        printf("%s\"%c\"", (cell > 1) ? "," : "", state->grid[row][col]);
    }
    printf("]");

    if (error_msg != NULL) {
        printf(",\"error\":");
        print_json_escaped(error_msg);
    } else {
        printf(",\"error\":null");
    }

    printf("}\n");
    fflush(stdout);
}

static bool parse_int_arg(const char *arg, int *out_val) {
    char *endptr = NULL;
    long val;

    if (arg == NULL || *arg == '\0') {
        return false;
    }

    errno = 0;
    val = strtol(arg, &endptr, 10);
    if (errno == ERANGE || endptr == arg || val < INT_MIN || val > INT_MAX) {
        return false;
    }
    while (isspace((unsigned char)*endptr)) {
        endptr++;
    }
    if (*endptr != '\0') {
        return false;
    }

    *out_val = (int)val;
    return true;
}

static void handle_new_command(BridgeState *state, const char *arg) {
    int mode_val = MODE_TWO_PLAYERS;
    int diff_val = AI_MEDIUM;

    if (arg != NULL && *arg != '\0') {
        char buf[LINE_BUFFER_SIZE];
        char *mode_tok;
        char *diff_tok;

        if (strlen(arg) >= sizeof(buf)) {
            print_state_json(state, false, "Parametres NEW trop longs.");
            return;
        }

        strcpy(buf, arg);
        mode_tok = strtok(buf, " \t");
        diff_tok = strtok(NULL, " \t");

        if (strtok(NULL, " \t") != NULL) {
            print_state_json(state, false, "Parametres NEW excedentaires.");
            return;
        }

        if (!parse_int_arg(mode_tok, &mode_val) ||
            (mode_val != MODE_TWO_PLAYERS && mode_val != MODE_VS_COMPUTER)) {
            print_state_json(state, false, "Mode de jeu invalide (attendu : 1 ou 2).");
            return;
        }

        if (diff_tok != NULL) {
            if (!parse_int_arg(diff_tok, &diff_val) ||
                diff_val < AI_EASY || diff_val > AI_HARD) {
                print_state_json(state, false, "Niveau de difficulte invalide (attendu : 1, 2 ou 3).");
                return;
            }
        }
    }

    reset_game(state, (GameMode)mode_val, (AiDifficulty)diff_val);
    print_state_json(state, true, NULL);
}

static void apply_turn_outcome(BridgeState *state, char actor) {
    if (get_winning_line(state->grid, actor, state->winning_line)) {
        state->status = GAME_WON;
        state->winner = actor;
    } else if (is_grid_full(state->grid)) {
        state->status = GAME_DRAW;
    } else {
        state->current_player = switch_player(actor);
    }
}

static void handle_move_command(BridgeState *state, const char *arg) {
    int cell = 0;

    if (state->status != GAME_PLAYING) {
        print_state_json(state, false, "La partie est deja terminee. Lancez une nouvelle partie.");
        return;
    }

    if (!parse_int_arg(arg, &cell) || cell < 1 || cell > TOTAL_CELLS) {
        print_state_json(state, false, "Numero de case invalide (attendu : 1 a 9).");
        return;
    }

    if (!is_cell_free(state->grid, cell)) {
        print_state_json(state, false, "Cette case est deja occupee.");
        return;
    }

    state->last_human_move = cell;
    state->last_computer_move = 0;

    place_move(state->grid, cell, state->current_player);
    apply_turn_outcome(state, state->current_player);

    /* En mode contre l'ordinateur, l'ordinateur (O) joue immediatement si la partie continue */
    if (state->mode == MODE_VS_COMPUTER &&
        state->status == GAME_PLAYING &&
        state->current_player == PLAYER_O) {
        int cpu_cell = choose_computer_move_with_difficulty(
            state->grid, state->difficulty, PLAYER_O
        );
        if (cpu_cell >= 1 && place_move(state->grid, cpu_cell, PLAYER_O)) {
            state->last_computer_move = cpu_cell;
            apply_turn_outcome(state, PLAYER_O);
        }
    }

    print_state_json(state, true, NULL);
}

static bool parse_grid_token(const char *token, char grid[GRID_SIZE][GRID_SIZE]) {
    int cell;

    if (token == NULL || strlen(token) != TOTAL_CELLS) {
        return false;
    }

    init_grid(grid);
    for (cell = 1; cell <= TOTAL_CELLS; cell++) {
        char ch = token[cell - 1];
        int row, col;
        cell_to_coords(cell, &row, &col);

        if (ch == PLAYER_X || ch == PLAYER_O) {
            grid[row][col] = ch;
        } else if (ch == '_' || ch == EMPTY_CELL) {
            grid[row][col] = EMPTY_CELL;
        } else {
            return false;
        }
    }

    return true;
}

static void handle_check_move_command(const char *arg) {
    BridgeState temp;
    char buf[LINE_BUFFER_SIZE];
    char *grid_tok;
    char *player_tok;
    char *cell_tok;
    char player;
    int cell = 0;

    reset_game(&temp, MODE_TWO_PLAYERS, AI_MEDIUM);

    if (arg == NULL || strlen(arg) >= sizeof(buf)) {
        print_state_json(&temp, false, "Parametres CHECK_MOVE invalides.");
        return;
    }

    strcpy(buf, arg);
    grid_tok = strtok(buf, " \t");
    player_tok = strtok(NULL, " \t");
    cell_tok = strtok(NULL, " \t");
    if (strtok(NULL, " \t") != NULL) {
        print_state_json(&temp, false, "Parametres CHECK_MOVE excedentaires.");
        return;
    }

    if (!parse_grid_token(grid_tok, temp.grid)) {
        print_state_json(&temp, false, "Grille invalide pour CHECK_MOVE.");
        return;
    }

    if (player_tok == NULL || strlen(player_tok) != 1 ||
        (player_tok[0] != PLAYER_X && player_tok[0] != PLAYER_O)) {
        print_state_json(&temp, false, "Symbole joueur invalide (attendu : X ou O).");
        return;
    }
    player = player_tok[0];
    temp.current_player = player;

    if (!parse_int_arg(cell_tok, &cell) || cell < 1 || cell > TOTAL_CELLS) {
        print_state_json(&temp, false, "Numero de case invalide (attendu : 1 a 9).");
        return;
    }

    if (get_winning_line(temp.grid, PLAYER_X, temp.winning_line) ||
        get_winning_line(temp.grid, PLAYER_O, temp.winning_line) ||
        is_grid_full(temp.grid)) {
        print_state_json(&temp, false, "La partie est deja terminee.");
        return;
    }

    if (!is_cell_free(temp.grid, cell)) {
        print_state_json(&temp, false, "Cette case est deja occupee.");
        return;
    }

    temp.last_human_move = cell;
    place_move(temp.grid, cell, player);
    apply_turn_outcome(&temp, player);
    print_state_json(&temp, true, NULL);
}

int main(void) {
    BridgeState state;
    char line[LINE_BUFFER_SIZE];

    /* Initialisation unique du generateur pseudo-aleatoire pour toute la session */
    srand((unsigned int)time(NULL));
    reset_game(&state, MODE_TWO_PLAYERS, AI_MEDIUM);

    while (fgets(line, sizeof(line), stdin) != NULL) {
        char *cmd;
        char *arg;
        size_t len = strlen(line);

        if (len > 0 && line[len - 1] != '\n' && !feof(stdin)) {
            int ch = getchar();
            if (ch != '\n' && ch != EOF) {
                while ((ch = getchar()) != '\n' && ch != EOF) {
                }
                print_state_json(&state, false, "Ligne de commande trop longue.");
                continue;
            }
        }

        cmd = strtok(line, " \t\r\n");
        if (cmd == NULL) {
            continue;
        }
        arg = strtok(NULL, "\r\n");

        if (strcmp(cmd, "NEW") == 0) {
            handle_new_command(&state, arg);
        } else if (strcmp(cmd, "MOVE") == 0) {
            handle_move_command(&state, arg);
        } else if (strcmp(cmd, "CHECK_MOVE") == 0) {
            handle_check_move_command(arg);
        } else if (strcmp(cmd, "STATE") == 0) {
            print_state_json(&state, true, NULL);
        } else if (strcmp(cmd, "QUIT") == 0) {
            printf("{\"ok\":true,\"quit\":true}\n");
            fflush(stdout);
            break;
        } else {
            print_state_json(&state, false, "Commande inconnue.");
        }
    }

    return EXIT_SUCCESS;
}
