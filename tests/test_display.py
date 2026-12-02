"""Tests for the ESP32 display's game state (dart_scoring.display)."""
# Test names describe the behaviour under test.
# pylint: disable=missing-function-docstring

from dart_scoring.display import display_state
from dart_scoring.game import Game
from dart_scoring.games import new_game


def test_players_scores_and_whose_turn_it_is():
    game = Game(["Johan", "Anna"])
    game.throw(20, 3)
    assert display_state(game.to_dict()) == {
        "players": [{"name": "Johan", "score": 441}, {"name": "Anna", "score": 501}],
        "turn": 0, "darts": ["T20"]}


def test_next_player_is_highlighted_while_the_finished_turn_stays_on_screen():
    game = Game(["Johan", "Anna"])
    for _ in range(3):
        game.throw(20, 1)
    shown = display_state(game.to_dict())
    assert shown["turn"] == 1 and shown["darts"] == ["20", "20", "20"]


def test_a_new_game_shows_no_darts():
    assert "darts" not in display_state(Game(["Johan", "Anna"]).to_dict())


def test_bust_message_replaces_the_darts():
    game = Game(["Johan", "Anna"])
    game.players[0].remaining = game.turn_start = 40
    game.throw(20, 3)
    shown = display_state(game.to_dict())
    assert "message" in shown and "darts" not in shown


def test_the_winner_is_announced():
    game = Game(["Johan", "Anna"])
    game.players[0].remaining = game.turn_start = 40
    game.throw(20, 2)
    shown = display_state(game.to_dict())
    assert shown["message"] == "Johan vinner!" and shown["turn"] == -1


def test_killer_shows_number_and_lives_in_ascii():
    game = new_game("killer", ["Johan", "Anna"], {"lives": 3})
    score = display_state(game.to_dict())["players"][0]["score"]
    assert score == f"{game.players[0].number} x3"
    assert score.isascii()


def test_at_most_six_players():
    game = Game([f"P{i}" for i in range(8)])
    assert len(display_state(game.to_dict())["players"]) == 6
