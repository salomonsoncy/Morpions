#ifndef MORPION_H
#define MORPION_H

#include <stdbool.h>

#define GRID_SIZE 3
#define TOTAL_CELLS (GRID_SIZE * GRID_SIZE)

#define PLAYER_X 'X'
#define PLAYER_O 'O'
#define EMPTY_CELL ' '

typedef enum {
    MODE_TWO_PLAYERS = 1,
    MODE_VS_COMPUTER = 2
} GameMode;

typedef enum {
    AI_EASY = 1,
    AI_MEDIUM = 2,
    AI_HARD = 3
} AiDifficulty;

/* Initialise toutes les cases de la grille avec EMPTY_CELL. */
void init_grid(char grid[GRID_SIZE][GRID_SIZE]);

/* Affiche la grille formatee dans la console (cases libres affichees comme espaces). */
void display_grid(char grid[GRID_SIZE][GRID_SIZE]);

/* Convertit un numero de case (1..9) en indices ligne et colonne (0..2). */
void cell_to_coords(int cell, int *row, int *col);

/* Retourne true si la case (1..9) est valide et libre, false sinon. */
bool is_cell_free(char grid[GRID_SIZE][GRID_SIZE], int cell);

/* Place le symbole du joueur sur la case (1..9). Retourne false si invalide ou occupee. */
bool place_move(char grid[GRID_SIZE][GRID_SIZE], int cell, char player);

/* Retourne true si le joueur specifie possede un alignement gagnant (ligne, colonne, diagonale). */
bool check_win(char grid[GRID_SIZE][GRID_SIZE], char player);

/* Detecte l'alignement gagnant du joueur et ecrit ses 3 numeros de case (1..9) dans out_line. */
bool get_winning_line(char grid[GRID_SIZE][GRID_SIZE], char player, int out_line[3]);

/* Retourne true si toutes les cases de la grille sont occupees. */
bool is_grid_full(char grid[GRID_SIZE][GRID_SIZE]);

/* Retourne le symbole du joueur suivant ('O' apres 'X', 'X' apres 'O'). */
char switch_player(char current_player);

/* Choisit aleatoirement une case libre (1..9) pour l'ordinateur, ou -1 si la grille est pleine. */
int choose_computer_move(char grid[GRID_SIZE][GRID_SIZE]);

/* Choisit un coup pour l'IA selon la difficulte (1: Facile, 2: Moyen, 3: Difficile / Minimax). */
int choose_computer_move_with_difficulty(
    char grid[GRID_SIZE][GRID_SIZE],
    AiDifficulty difficulty,
    char ai_player
);

/* Lit un entier valide dans [min, max] depuis stdin. Retourne false en cas d'EOF. */
bool read_int_in_range(const char *prompt, int min, int max, int *out_value);

/* Demande et valide le choix d'une case libre (1..9) au joueur courant. Retourne false en cas d'EOF. */
bool read_player_move(char grid[GRID_SIZE][GRID_SIZE], char player, int *out_cell);

/* Demande le mode de jeu au demarrage (1: 2 joueurs, 2: contre ordinateur). */
bool read_game_mode(GameMode *out_mode);

/* Demande le niveau de difficulte de l'IA (1: Facile, 2: Moyen, 3: Difficile). */
bool read_ai_difficulty(AiDifficulty *out_difficulty);

#endif /* MORPION_H */
