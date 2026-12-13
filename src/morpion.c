#include "morpion.h"

#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define INPUT_BUFFER_SIZE 128

/* Vide le reste de la ligne courante sur stdin si fgets n'a pas lu le '\n'. */
static void discard_remaining_line(void) {
    int ch;
    while ((ch = getchar()) != '\n' && ch != EOF) {
        /* Ignorer les caracteres excedentaires */
    }
}

/* Parse une chaine representant exactement un entier dans [min, max] (espaces autour autorises). */
static bool parse_strict_int(const char *str, int min, int max, int *out_value) {
    const char *cursor = str;
    char *endptr = NULL;
    long parsed;

    if (str == NULL || out_value == NULL) {
        return false;
    }

    while (isspace((unsigned char)*cursor)) {
        cursor++;
    }

    /* Saisie vide ou uniquement composee d'espaces */
    if (*cursor == '\0') {
        return false;
    }

    errno = 0;
    parsed = strtol(cursor, &endptr, 10);

    if (errno == ERANGE || endptr == cursor) {
        return false;
    }

    while (isspace((unsigned char)*endptr)) {
        endptr++;
    }

    if (*endptr != '\0') {
        return false;
    }

    if (parsed < min || parsed > max || parsed < INT_MIN || parsed > INT_MAX) {
        return false;
    }

    *out_value = (int)parsed;
    return true;
}

void init_grid(char grid[GRID_SIZE][GRID_SIZE]) {
    int row;
    int col;

    for (row = 0; row < GRID_SIZE; row++) {
        for (col = 0; col < GRID_SIZE; col++) {
            grid[row][col] = EMPTY_CELL;
        }
    }
}

void display_grid(char grid[GRID_SIZE][GRID_SIZE]) {
    int row;
    int col;

    printf("\n");
    printf("  +---+---+---+\n");
    for (row = 0; row < GRID_SIZE; row++) {
        printf("  |");
        for (col = 0; col < GRID_SIZE; col++) {
            printf(" %c |", grid[row][col]);
        }
        printf("\n");
        printf("  +---+---+---+\n");
    }
    printf("\n");
}

void cell_to_coords(int cell, int *row, int *col) {
    if (row == NULL || col == NULL) {
        return;
    }
    if (cell < 1 || cell > TOTAL_CELLS) {
        *row = 0;
        *col = 0;
        return;
    }
    *row = (cell - 1) / GRID_SIZE;
    *col = (cell - 1) % GRID_SIZE;
}

bool is_cell_free(char grid[GRID_SIZE][GRID_SIZE], int cell) {
    int row;
    int col;

    if (cell < 1 || cell > TOTAL_CELLS) {
        return false;
    }

    cell_to_coords(cell, &row, &col);
    return grid[row][col] == EMPTY_CELL;
}

bool place_move(char grid[GRID_SIZE][GRID_SIZE], int cell, char player) {
    int row;
    int col;

    if (player != PLAYER_X && player != PLAYER_O) {
        return false;
    }

    if (!is_cell_free(grid, cell)) {
        return false;
    }

    cell_to_coords(cell, &row, &col);
    grid[row][col] = player;
    return true;
}

bool get_winning_line(char grid[GRID_SIZE][GRID_SIZE], char player, int out_line[3]) {
    static const int lines[8][3] = {
        {1, 2, 3}, {4, 5, 6}, {7, 8, 9}, /* Lignes */
        {1, 4, 7}, {2, 5, 8}, {3, 6, 9}, /* Colonnes */
        {1, 5, 9}, {3, 5, 7}             /* Diagonales */
    };
    int i;

    if (player != PLAYER_X && player != PLAYER_O) {
        return false;
    }

    for (i = 0; i < 8; i++) {
        int r0, c0, r1, c1, r2, c2;
        cell_to_coords(lines[i][0], &r0, &c0);
        cell_to_coords(lines[i][1], &r1, &c1);
        cell_to_coords(lines[i][2], &r2, &c2);

        if (grid[r0][c0] == player && grid[r1][c1] == player && grid[r2][c2] == player) {
            if (out_line != NULL) {
                out_line[0] = lines[i][0];
                out_line[1] = lines[i][1];
                out_line[2] = lines[i][2];
            }
            return true;
        }
    }

    return false;
}

bool check_win(char grid[GRID_SIZE][GRID_SIZE], char player) {
    return get_winning_line(grid, player, NULL);
}

bool is_grid_full(char grid[GRID_SIZE][GRID_SIZE]) {
    int row;
    int col;

    for (row = 0; row < GRID_SIZE; row++) {
        for (col = 0; col < GRID_SIZE; col++) {
            if (grid[row][col] == EMPTY_CELL) {
                return false;
            }
        }
    }

    return true;
}

char switch_player(char current_player) {
    return (current_player == PLAYER_X) ? PLAYER_O : PLAYER_X;
}

static int find_immediate_winning_move(char grid[GRID_SIZE][GRID_SIZE], char player) {
    int cell;

    for (cell = 1; cell <= TOTAL_CELLS; cell++) {
        if (is_cell_free(grid, cell)) {
            int row;
            int col;
            bool wins;

            cell_to_coords(cell, &row, &col);
            grid[row][col] = player;
            wins = check_win(grid, player);
            grid[row][col] = EMPTY_CELL;

            if (wins) {
                return cell;
            }
        }
    }

    return -1;
}

static int minimax_score(
    char grid[GRID_SIZE][GRID_SIZE],
    int depth,
    bool is_maximizing,
    int alpha,
    int beta,
    char ai_player,
    char human_player
) {
    int cell;

    if (check_win(grid, ai_player)) {
        return 10 - depth;
    }
    if (check_win(grid, human_player)) {
        return depth - 10;
    }
    if (is_grid_full(grid)) {
        return 0;
    }

    if (is_maximizing) {
        int best = -1000;
        for (cell = 1; cell <= TOTAL_CELLS; cell++) {
            if (is_cell_free(grid, cell)) {
                int row;
                int col;
                int score;

                cell_to_coords(cell, &row, &col);
                grid[row][col] = ai_player;
                score = minimax_score(grid, depth + 1, false, alpha, beta, ai_player, human_player);
                grid[row][col] = EMPTY_CELL;

                if (score > best) {
                    best = score;
                }
                if (best > alpha) {
                    alpha = best;
                }
                if (beta <= alpha) {
                    break;
                }
            }
        }
        return best;
    } else {
        int best = 1000;
        for (cell = 1; cell <= TOTAL_CELLS; cell++) {
            if (is_cell_free(grid, cell)) {
                int row;
                int col;
                int score;

                cell_to_coords(cell, &row, &col);
                grid[row][col] = human_player;
                score = minimax_score(grid, depth + 1, true, alpha, beta, ai_player, human_player);
                grid[row][col] = EMPTY_CELL;

                if (score < best) {
                    best = score;
                }
                if (best < beta) {
                    beta = best;
                }
                if (beta <= alpha) {
                    break;
                }
            }
        }
        return best;
    }
}

static int choose_minimax_move(char grid[GRID_SIZE][GRID_SIZE], char ai_player) {
    char human_player = switch_player(ai_player);
    int best_score = -1000;
    int best_moves[TOTAL_CELLS];
    int best_count = 0;
    int cell;

    for (cell = 1; cell <= TOTAL_CELLS; cell++) {
        if (is_cell_free(grid, cell)) {
            int row;
            int col;
            int score;

            cell_to_coords(cell, &row, &col);
            grid[row][col] = ai_player;
            score = minimax_score(grid, 0, false, -1000, 1000, ai_player, human_player);
            grid[row][col] = EMPTY_CELL;

            if (score > best_score) {
                best_score = score;
                best_moves[0] = cell;
                best_count = 1;
            } else if (score == best_score) {
                best_moves[best_count++] = cell;
            }
        }
    }

    if (best_count == 0) {
        return -1;
    }

    return best_moves[rand() % best_count];
}

int choose_computer_move(char grid[GRID_SIZE][GRID_SIZE]) {
    int free_cells[TOTAL_CELLS];
    int free_count = 0;
    int cell;

    for (cell = 1; cell <= TOTAL_CELLS; cell++) {
        if (is_cell_free(grid, cell)) {
            free_cells[free_count++] = cell;
        }
    }

    if (free_count == 0) {
        return -1;
    }

    return free_cells[rand() % free_count];
}

int choose_computer_move_with_difficulty(
    char grid[GRID_SIZE][GRID_SIZE],
    AiDifficulty difficulty,
    char ai_player
) {
    char opponent;
    int tactical_move;

    if (ai_player != PLAYER_X && ai_player != PLAYER_O) {
        ai_player = PLAYER_O;
    }
    opponent = switch_player(ai_player);

    if (is_grid_full(grid)) {
        return -1;
    }

    switch (difficulty) {
        case AI_EASY:
            return choose_computer_move(grid);

        case AI_MEDIUM:
            tactical_move = find_immediate_winning_move(grid, ai_player);
            if (tactical_move != -1) {
                return tactical_move;
            }
            tactical_move = find_immediate_winning_move(grid, opponent);
            if (tactical_move != -1) {
                return tactical_move;
            }
            return choose_computer_move(grid);

        case AI_HARD:
            return choose_minimax_move(grid, ai_player);

        default:
            return choose_computer_move(grid);
    }
}

bool read_int_in_range(const char *prompt, int min, int max, int *out_value) {
    char buffer[INPUT_BUFFER_SIZE];

    for (;;) {
        if (prompt != NULL) {
            printf("%s", prompt);
            fflush(stdout);
        }

        if (fgets(buffer, sizeof(buffer), stdin) == NULL) {
            return false;
        }

        /* Si la ligne depasse la taille du buffer, vider le reste pour ne pas polluer le tour suivant */
        if (strchr(buffer, '\n') == NULL) {
            discard_remaining_line();
            printf("Erreur : saisie trop longue. Veuillez entrer un nombre entre %d et %d.\n", min, max);
            continue;
        }

        if (parse_strict_int(buffer, min, max, out_value)) {
            return true;
        }

        printf("Erreur : veuillez saisir un entier valide compris entre %d et %d.\n", min, max);
    }
}

bool read_player_move(char grid[GRID_SIZE][GRID_SIZE], char player, int *out_cell) {
    char prompt[96];
    int chosen_cell;

    snprintf(prompt, sizeof(prompt), "Joueur %c, choisissez une case (1-9) : ", player);

    for (;;) {
        if (!read_int_in_range(prompt, 1, TOTAL_CELLS, &chosen_cell)) {
            return false;
        }

        if (is_cell_free(grid, chosen_cell)) {
            *out_cell = chosen_cell;
            return true;
        }

        printf("Erreur : la case %d est deja occupee. Choisissez une autre case.\n", chosen_cell);
    }
}

bool read_game_mode(GameMode *out_mode) {
    int choice;

    printf("Choisissez un mode de jeu :\n");
    printf("  1. 2 joueurs (Humain vs Humain)\n");
    printf("  2. Contre l'ordinateur (Humain X vs Ordinateur O)\n");

    if (!read_int_in_range("Votre choix (1 ou 2) : ", MODE_TWO_PLAYERS, MODE_VS_COMPUTER, &choice)) {
        return false;
    }

    *out_mode = (GameMode)choice;
    return true;
}

bool read_ai_difficulty(AiDifficulty *out_difficulty) {
    int choice;

    printf("Choisissez le niveau de l'ordinateur :\n");
    printf("  1. Facile (aleatoire)\n");
    printf("  2. Moyen (tactique locale)\n");
    printf("  3. Difficile (Minimax optimal)\n");

    if (!read_int_in_range("Votre choix (1, 2 ou 3) : ", AI_EASY, AI_HARD, &choice)) {
        return false;
    }

    *out_difficulty = (AiDifficulty)choice;
    return true;
}
