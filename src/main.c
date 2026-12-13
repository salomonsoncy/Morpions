#include "morpion.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

int main(void) {
    char grid[GRID_SIZE][GRID_SIZE];
    char current_player = PLAYER_X;
    GameMode mode = MODE_TWO_PLAYERS;
    AiDifficulty difficulty = AI_MEDIUM;
    bool game_over = false;

    /* Initialisation unique du generateur pseudo-aleatoire pour le mode ordinateur */
    srand((unsigned int)time(NULL));

    printf("========================================\n");
    printf("          TIC-TAC-TOES BY SLMN          \n");
    printf("========================================\n\n");

    if (!read_game_mode(&mode)) {
        printf("\nFin de saisie detectee. Fermeture du programme.\n");
        return EXIT_SUCCESS;
    }

    if (mode == MODE_VS_COMPUTER && !read_ai_difficulty(&difficulty)) {
        printf("\nFin de saisie detectee. Fermeture du programme.\n");
        return EXIT_SUCCESS;
    }

    init_grid(grid);
    printf("\nNumerotation des cases : 1-3 (haut), 4-6 (milieu), 7-9 (bas).\n");

    while (!game_over) {
        int move = -1;

        display_grid(grid);

        if (mode == MODE_VS_COMPUTER && current_player == PLAYER_O) {
            move = choose_computer_move_with_difficulty(grid, difficulty, PLAYER_O);
            printf("L'ordinateur (O) joue la case %d.\n", move);
        } else {
            if (!read_player_move(grid, current_player, &move)) {
                printf("\nFin de saisie detectee. Partie interrompue proprement.\n");
                return EXIT_SUCCESS;
            }
        }

        if (!place_move(grid, move, current_player)) {
            fprintf(stderr, "Erreur interne : impossible de jouer la case %d.\n", move);
            return EXIT_FAILURE;
        }

        if (check_win(grid, current_player)) {
            display_grid(grid);
            if (mode == MODE_VS_COMPUTER && current_player == PLAYER_O) {
                printf("Victoire de l'ordinateur (%c) !\n", current_player);
            } else {
                printf("Victoire du joueur %c !\n", current_player);
            }
            game_over = true;
        } else if (is_grid_full(grid)) {
            display_grid(grid);
            printf("Match nul ! Toutes les cases sont occupees.\n");
            game_over = true;
        } else {
            current_player = switch_player(current_player);
        }
    }

    return EXIT_SUCCESS;
}
