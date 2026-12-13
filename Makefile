CC = gcc
CFLAGS = -std=c99 -Wall -Wextra -Werror -pedantic -O2 -Iinclude

TARGET = morpion
BRIDGE_TARGET = morpion_bridge
TEST_TARGET = test_morpion

all: $(TARGET) $(BRIDGE_TARGET)

$(TARGET): src/main.c src/morpion.c include/morpion.h
	$(CC) $(CFLAGS) src/main.c src/morpion.c -o $(TARGET)

$(BRIDGE_TARGET): src/bridge.c src/morpion.c include/morpion.h
	$(CC) $(CFLAGS) src/bridge.c src/morpion.c -o $(BRIDGE_TARGET)

test: $(TEST_TARGET)
	./$(TEST_TARGET)

$(TEST_TARGET): tests/test_morpion.c src/morpion.c include/morpion.h
	$(CC) $(CFLAGS) tests/test_morpion.c src/morpion.c -o $(TEST_TARGET)

clean:
	rm -f $(TARGET) $(TARGET).exe $(BRIDGE_TARGET) $(BRIDGE_TARGET).exe $(TEST_TARGET) $(TEST_TARGET).exe

.PHONY: all test clean
