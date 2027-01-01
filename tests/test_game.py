from unittest.mock import patch

from game import generate_room, render_map, talk_to_creature


@patch("game.ollama.chat")
def test_generate_room_parses_structured_llm_output(mock_chat):
    mock_chat.return_value = {
        "message": {
            "content": '{"atmosphere": "A sunken library.", "enemy_name": "Ash Wraith", "enemy_hp": 11, "enemy_attack": 3, "loot_name": null, "heal_amount": 0}'
        }
    }
    room = generate_room(1, 2, 4)
    assert room.enemy_name == "Ash Wraith"
    assert room.enemy_hp == 11


@patch("game.ollama.chat", side_effect=OSError("Ollama offline"))
def test_generate_room_falls_back_gracefully(mock_chat):
    room = generate_room(2, 1, 3)
    assert room.atmosphere != ""


@patch("game.ollama.chat")
def test_talk_to_creature_tracks_history_and_persuasion(mock_chat):
    mock_chat.return_value = {
        "message": {
            "content": '{"reply": "A fair riddle. Pass, traveler.", "mood": "amused", "persuaded": true, "attacks_now": false}'
        }
    }
    history: list[dict[str, str]] = []
    turn = talk_to_creature("Sphinx", "Dusty vault", history, "What walks on four legs?")
    assert turn.persuaded is True
    assert turn.mood == "amused"
    assert len(history) == 2


def test_render_map_marks_player_and_exit():
    rendered = render_map(0, 0, {(0, 0)})
    assert "@" in rendered
    assert "X" in rendered
