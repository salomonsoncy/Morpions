#include "morpion.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>

static void test_init_and_availability(void) {
    char grid[GRID_SIZE][GRID_SIZE];
    int cell;

    init_grid(grid);
    assert(!is_grid_full(grid));

    for (cell = 1; cell <= TOTAL_CELLS; cell++) {
        assert(is_cell_free(grid, cell));
    }

    assert(!is_cell_free(grid, 0));
    assert(!is_cell_free(grid, 10));
    assert(!is_cell_free(grid, -5));
}

static void test_cell_to_coords(void) {
    int row;
    int col;

    cell_to_coords(1, &row, &col);
    assert(row == 0 && col == 0);

    cell_to_coords(5, &row, &col);
    assert(row == 1 && col == 1);

    cell_to_coords(9, &row, &col);
    assert(row == 2 && col == 2);

    cell_to_coords(6, &row, &col);
    assert(row == 1 && col == 2);
}

static void test_place_move_and_switch(void) {
    char grid[GRID_SIZE][GRID_SIZE];

    init_grid(grid);
    assert(place_move(grid, 5, PLAYER_X));
    assert(!is_cell_free(grid, 5));
    assert(!place_move(grid, 5, PLAYER_O));
    assert(!place_move(grid, 0, PLAYER_O));
    assert(!place_move(grid, 10, PLAYER_O));
    assert(!place_move(grid, 1, 'Z'));

    assert(switch_player(PLAYER_X) == PLAYER_O);
    assert(switch_player(PLAYER_O) == PLAYER_X);
}

static void test_all_eight_win_lines(void) {
    static const int win_lines[8][3] = {
        {1, 2, 3}, /* Ligne 1 */
        {4, 5, 6}, /* Ligne 2 */
        {7, 8, 9}, /* Ligne 3 */
        {1, 4, 7}, /* Colonne 1 */
        {2, 5, 8}, /* Colonne 2 */
        {3, 6, 9}, /* Colonne 3 */
        {1, 5, 9}, /* Diagonale principale */
        {3, 5, 7}  /* Diagonale secondaire */
    };
    size_t i;

    for (i = 0; i < 8; i++) {
        char grid[GRID_SIZE][GRID_SIZE];
        int detected_line[3] = {0, 0, 0};
        init_grid(grid);

        assert(place_move(grid, win_lines[i][0], PLAYER_X));
        assert(!check_win(grid, PLAYER_X));
        assert(place_move(grid, win_lines[i][1], PLAYER_X));
        assert(!check_win(grid, PLAYER_X));
        assert(place_move(grid, win_lines[i][2], PLAYER_X));

        assert(check_win(grid, PLAYER_X));
        assert(get_winning_line(grid, PLAYER_X, detected_line));
        assert(detected_line[0] == win_lines[i][0]);
        assert(detected_line[1] == win_lines[i][1]);
        assert(detected_line[2] == win_lines[i][2]);
        assert(!check_win(grid, PLAYER_O));
    }
}

static void test_draw_detection(void) {
    char grid[GRID_SIZE][GRID_SIZE];
    /* Grille complete sans gagnant :
       X | O | X
       X | O | O
       O | X | X
    */
    const char moves[TOTAL_CELLS] = {
        PLAYER_X, PLAYER_O, PLAYER_X,
        PLAYER_X, PLAYER_O, PLAYER_O,
        PLAYER_O, PLAYER_X, PLAYER_X
    };
    int i;

    init_grid(grid);
    for (i = 0; i < TOTAL_CELLS; i++) {
        assert(place_move(grid, i + 1, moves[i]));
    }

    assert(is_grid_full(grid));
    assert(!check_win(grid, PLAYER_X));
    assert(!check_win(grid, PLAYER_O));
    assert(choose_computer_move(grid) == -1);
}

static void test_computer_picks_only_free_cells(void) {
    char grid[GRID_SIZE][GRID_SIZE];
    int iteration;

    srand(42U);

    for (iteration = 0; iteration < 200; iteration++) {
        int cell;
        init_grid(grid);

        /* Remplir toutes les cases sauf 4 et 8 */
        assert(place_move(grid, 1, PLAYER_X));
        assert(place_move(grid, 2, PLAYER_O));
        assert(place_move(grid, 3, PLAYER_X));
        assert(place_move(grid, 5, PLAYER_O));
        assert(place_move(grid, 6, PLAYER_X));
        assert(place_move(grid, 7, PLAYER_O));
        assert(place_move(grid, 9, PLAYER_X));

        cell = choose_computer_move(grid);
        assert(cell == 4 || cell == 8);
        assert(is_cell_free(grid, cell));
    }
}

static void test_ai_medium_and_hard_behavior(void) {
    char grid[GRID_SIZE][GRID_SIZE];
    int move;

    /* 1. Moyen & Difficile prennent un coup gagnant immediat */
    init_grid(grid);
    assert(place_move(grid, 1, PLAYER_O));
    assert(place_move(grid, 2, PLAYER_O));
    assert(place_move(grid, 4, PLAYER_X));
    assert(place_move(grid, 7, PLAYER_X));
    move = choose_computer_move_with_difficulty(grid, AI_MEDIUM, PLAYER_O);
    assert(move == 3);
    move = choose_computer_move_with_difficulty(grid, AI_HARD, PLAYER_O);
    assert(move == 3);

    /* 2. Moyen & Difficile bloquent une menace immediate de X */
    init_grid(grid);
    assert(place_move(grid, 1, PLAYER_X));
    assert(place_move(grid, 5, PLAYER_X));
    assert(place_move(grid, 2, PLAYER_O));
    move = choose_computer_move_with_difficulty(grid, AI_MEDIUM, PLAYER_O);
    assert(move == 9);
    move = choose_computer_move_with_difficulty(grid, AI_HARD, PLAYER_O);
    assert(move == 9);

    /* 3. Difficile (Minimax) repond au coin par le centre face a un premier coup en 1 */
    init_grid(grid);
    assert(place_move(grid, 1, PLAYER_X));
    move = choose_computer_move_with_difficulty(grid, AI_HARD, PLAYER_O);
    assert(move == 5);
}

static bool simulate_minimax_never_loses(
    char grid[GRID_SIZE][GRID_SIZE],
    char turn
) {
    int cell;

    if (check_win(grid, PLAYER_X)) {
        return false; /* Humain X a gagne -> echec de l'IA imbattable */
    }
    if (check_win(grid, PLAYER_O) || is_grid_full(grid)) {
        return true;
    }

    if (turn == PLAYER_O) {
        int ai_move = choose_computer_move_with_difficulty(grid, AI_HARD, PLAYER_O);
        int row, col;
        assert(ai_move >= 1 && ai_move <= TOTAL_CELLS);
        cell_to_coords(ai_move, &row, &col);
        grid[row][col] = PLAYER_O;
        {
            bool ok = simulate_minimax_never_loses(grid, PLAYER_X);
            grid[row][col] = EMPTY_CELL;
            return ok;
        }
    } else {
        for (cell = 1; cell <= TOTAL_CELLS; cell++) {
            if (is_cell_free(grid, cell)) {
                int row, col;
                bool ok;
                cell_to_coords(cell, &row, &col);
                grid[row][col] = PLAYER_X;
                ok = simulate_minimax_never_loses(grid, PLAYER_O);
                grid[row][col] = EMPTY_CELL;
                if (!ok) {
                    return false;
                }
            }
        }
        return true;
    }
}

static void test_hard_ai_is_unbeatable(void) {
    char grid[GRID_SIZE][GRID_SIZE];
    init_grid(grid);
    srand(123U);
    assert(simulate_minimax_never_loses(grid, PLAYER_X));
}

int main(void) {
    test_init_and_availability();
    test_cell_to_coords();
    test_place_move_and_switch();
    test_all_eight_win_lines();
    test_draw_detection();
    test_computer_picks_only_free_cells();
    test_ai_medium_and_hard_behavior();
    test_hard_ai_is_unbeatable();

    printf("Tous les tests unitaires ont reussi !\n");
    return EXIT_SUCCESS;
}
