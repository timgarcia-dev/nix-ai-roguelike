from unittest.mock import patch

from game import (
    create_player,
    generate_room,
    generate_theme_archetypes,
    generate_theme_flavor,
    render_map,
    talk_to_creature,
)


def test_create_player_classes():
    warrior = create_player("1")
    rogue = create_player("2")
    scholar = create_player("3")
    assert warrior.char_class == "Warrior" and warrior.atk_bonus == 2
    assert rogue.char_class == "Rogue" and rogue.crit_chance == 0.40
    assert scholar.char_class == "Scholar" and scholar.inventory[0].name == "Arcane Surge"


@patch("game.ollama.chat")
def test_generate_room_parses_structured_llm_output_with_loot(mock_chat):
    mock_chat.return_value = {
        "message": {
            "content": '{"atmosphere": "A sunken library.", "enemy_name": "Ash Wraith", "enemy_hp": 11, "enemy_attack": 3, "loot": {"name": "Runed Blade", "kind": "weapon", "power": 3}}'
        }
    }
    room = generate_room(1, 2, 4, "Warrior")
    assert room.enemy_name == "Ash Wraith"
    assert room.loot is not None
    assert room.loot.kind == "weapon"


@patch("game.ollama.chat", side_effect=OSError("Ollama offline"))
def test_generate_final_boss_fallback(mock_chat):
    boss_room = generate_room(4, 4, 9, "Rogue")
    assert boss_room.enemy_name == "Obsidian Wyrm"
    assert boss_room.enemy_hp == 24


@patch("game.ollama.chat")
def test_talk_to_creature_tracks_history_and_persuasion(mock_chat):
    mock_chat.return_value = {
        "message": {
            "content": '{"reply": "A fair riddle. Pass, traveler.", "mood": "amused", "persuaded": true, "attacks_now": false}'
        }
    }
    history: list[dict[str, str]] = []
    turn = talk_to_creature("Sphinx", "Dusty vault", history, "What walks on four legs?", "Scholar")
    assert turn.persuaded is True
    assert len(history) == 2


def test_render_map_marks_player_and_exit():
    rendered = render_map(0, 0, {(0, 0)})
    assert "@" in rendered
    assert "X" in rendered


@patch("game.ollama.chat")
def test_generate_room_passes_custom_theme_to_llm(mock_chat):
    mock_chat.return_value = {
        "message": {
            "content": '{"atmosphere": "Neon sparks rain across a zero-gravity docking bay.", "enemy_name": "Rogue Security Drone", "enemy_hp": 10, "enemy_attack": 3, "loot": {"name": "Plasma Torch", "kind": "weapon", "power": 3}}'
        }
    }
    room = generate_room(1, 1, 3, "Rogue", theme="cyberpunk space station")
    sent_prompt = mock_chat.call_args.kwargs["messages"][0]["content"]
    assert "cyberpunk space station" in sent_prompt
    assert room.enemy_name == "Rogue Security Drone"


@patch("game.ollama.chat")
def test_generate_theme_flavor_returns_clean_verb(mock_chat):
    mock_chat.return_value = {"message": {"content": '{"attack_verb": "Blast!"}'}}
    flavor = generate_theme_flavor("cyberpunk space station")
    assert flavor.attack_verb == "blast"


@patch("game.ollama.chat")
def test_generate_theme_archetypes_customizes_titles_and_items(mock_chat):
    mock_chat.return_value = {
        "message": {
            "content": '{"bruiser": {"title": "Street Samurai", "starter_item": "Stim Pack"}, "trickster": {"title": "Netrunner", "starter_item": "EMP Spike"}, "mystic": {"title": "Technomancer", "starter_item": "Nano Swarm"}}'
        }
    }
    table = generate_theme_archetypes("cyberpunk space station")
    player = create_player("2", table)
    assert player.char_class == "Netrunner"
    assert player.inventory[0].name == "EMP Spike"
    assert player.crit_chance == 0.40

@patch("game.ollama.chat")
def test_loot_item_effects_and_silver_tongue_persuasion(mock_chat):
    mock_chat.return_value = {
        "message": {
            "content": '{"reply": "Your silver tongue sways me.", "mood": "peaceful", "persuaded": true, "attacks_now": false}'
        }
    }
    history: list[dict[str, str]] = []
    turn = talk_to_creature("Guard", "Vault door", history, "Let me pass [silver_tongue]", "Rogue", "classic")
    sent_system = mock_chat.call_args.kwargs["messages"][0]["content"]
    assert "silver-tongued" in sent_system
    assert turn.persuaded is True
