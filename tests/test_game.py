from unittest.mock import patch

from game import generate_room, negotiate_with_enemy, render_map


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
def test_negotiate_with_enemy_persuaded(mock_chat):
    mock_chat.return_value = {
        "message": {
            "content": '{"reply": "Your tribute satisfies me. Pass, mortal.", "persuaded": true}'
        }
    }
    outcome = negotiate_with_enemy("Gatekeeper", "Iron hall", "I offer ancient lore.")
    assert outcome.persuaded is True


def test_render_map_marks_player_and_exit():
    rendered = render_map(0, 0, {(0, 0)})
    assert "@" in rendered
    assert "X" in rendered
