import os
import random
from typing import Literal

import ollama
from pydantic import BaseModel, Field, ValidationError
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

MODEL = os.getenv("DM_MODEL", "llama3.2:3b")
GRID_SIZE = 5
console = Console()

LLM_ERRORS = (ollama.ResponseError, ollama.RequestError, ValidationError, OSError, ValueError)


class LootItem(BaseModel):
    name: str = Field(..., description="Short fantasy item name.")
    kind: Literal["healing", "weapon", "relic"] = Field(default="healing")
    power: int = Field(default=4, ge=1, le=12, description="Heal HP, +ATK bonus, or relic burst damage.")


class RoomEncounter(BaseModel):
    atmosphere: str = Field(..., description="1-2 vivid sentences describing the dungeon room.")
    enemy_name: str | None = Field(default=None, description="Monster name, or null if safe.")
    enemy_hp: int = Field(default=0, ge=0, le=35)
    enemy_attack: int = Field(default=0, ge=0, le=7)
    loot: LootItem | None = Field(default=None, description="Optional item found in the chamber.")


class DialogueTurn(BaseModel):
    reply: str = Field(..., description="1-3 sentence in-character response from the creature.")
    mood: str = Field(..., description="One-word mood: hostile, wary, intrigued, amused, or peaceful.")
    persuaded: bool = Field(..., description="True only if the creature decides to stop fighting and let the player pass.")
    attacks_now: bool = Field(..., description="True if the player insulted or provoked the creature into attacking immediately.")


class Player(BaseModel):
    char_class: Literal["Warrior", "Rogue", "Scholar"]
    hp: int
    max_hp: int
    atk_bonus: int
    crit_chance: float
    inventory: list[LootItem] = Field(default_factory=list)


CLASSES: dict[str, dict] = {
    "1": {
        "char_class": "Warrior",
        "hp": 32,
        "max_hp": 32,
        "atk_bonus": 2,
        "crit_chance": 0.15,
        "starter": LootItem(name="Iron Ration", kind="healing", power=6),
    },
    "2": {
        "char_class": "Rogue",
        "hp": 25,
        "max_hp": 25,
        "atk_bonus": 1,
        "crit_chance": 0.40,
        "starter": LootItem(name="Smoke Bomb", kind="relic", power=8),
    },
    "3": {
        "char_class": "Scholar",
        "hp": 22,
        "max_hp": 22,
        "atk_bonus": 0,
        "crit_chance": 0.20,
        "starter": LootItem(name="Aether Tome", kind="relic", power=10),
    },
}


def create_player(choice: str) -> Player:
    spec = CLASSES.get(choice, CLASSES["1"])
    return Player(
        char_class=spec["char_class"],
        hp=spec["hp"],
        max_hp=spec["max_hp"],
        atk_bonus=spec["atk_bonus"],
        crit_chance=spec["crit_chance"],
        inventory=[spec["starter"].model_copy()],
    )


def generate_room(x: int, y: int, depth: int, char_class: str = "Warrior") -> RoomEncounter:
    """Ask the local Ollama Dungeon Master for a schema-locked room or final boss encounter."""
    if (x, y) == (0, 0):
        return RoomEncounter(
            atmosphere="Torchlight flickers across damp flagstones at the dungeon entrance.",
        )

    is_boss = (x, y) == (GRID_SIZE - 1, GRID_SIZE - 1)
    if is_boss:
        prompt = (
            f"Create an epic dark-fantasy FINAL BOSS guarding the dungeon exit against a {char_class}. "
            "Set enemy_hp between 22 and 28, enemy_attack between 4 and 6, and loot to a legendary relic."
        )
    else:
        prompt = (
            f"Generate a dark-fantasy dungeon encounter for room ({x},{y}) at depth {depth}. "
            "Keep stats balanced: enemy_hp between 6 and 16, enemy_attack between 2 and 4. "
            "Include occasional loot (kind='healing' with power 4-7, or kind='weapon'/'relic' with power 2-5). "
            "Make roughly 30% of rooms empty of enemies."
        )

    try:
        res = ollama.chat(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            format=RoomEncounter.model_json_schema(),
            options={"temperature": 0.75},
        )
        encounter = RoomEncounter.model_validate_json(res["message"]["content"])
        if is_boss and not encounter.enemy_name:
            encounter.enemy_name = "Archon of Ash"
            encounter.enemy_hp = 24
            encounter.enemy_attack = 5
        return encounter
    except LLM_ERRORS:
        if is_boss:
            return RoomEncounter(
                atmosphere="A towering obsidian altar hums before the exit stairs—guarded by a Wyrm!",
                enemy_name="Obsidian Wyrm",
                enemy_hp=24,
                enemy_attack=5,
                loot=LootItem(name="Crown of the Deep", kind="relic", power=10),
            )
        has_enemy = random.random() < 0.65
        return RoomEncounter(
            atmosphere="Shadows shift along cracked stone walls slick with moisture.",
            enemy_name="Crypt Skeleton" if has_enemy else None,
            enemy_hp=random.randint(7, 13) if has_enemy else 0,
            enemy_attack=3 if has_enemy else 0,
            loot=LootItem(name="Bitter Tonic", kind="healing", power=5) if not has_enemy else None,
        )


def talk_to_creature(
    enemy_name: str,
    atmosphere: str,
    history: list[dict[str, str]],
    player_line: str,
    char_class: str = "Warrior",
) -> DialogueTurn:
    """Continue a multi-turn in-character conversation with a dungeon creature."""
    system_prompt = (
        f"You are {enemy_name} in a dark-fantasy dungeon ({atmosphere}). "
        f"You are speaking to a {char_class}. Roleplay naturally in 1-3 vivid sentences. "
        "Set persuaded=true only when the player genuinely wins you over or solves your challenge. "
        "Set attacks_now=true if the player threatens, mocks, or bores you."
    )
    messages = [{"role": "system", "content": system_prompt}, *history, {"role": "user", "content": player_line}]
    try:
        res = ollama.chat(
            model=MODEL,
            messages=messages,
            format=DialogueTurn.model_json_schema(),
            options={"temperature": 0.75},
        )
        turn = DialogueTurn.model_validate_json(res["message"]["content"])
        history.append({"role": "user", "content": player_line})
        history.append({"role": "assistant", "content": turn.reply})
        return turn
    except LLM_ERRORS:
        return DialogueTurn(
            reply=f"{enemy_name} eyes you silently in the torchlight.",
            mood="wary",
            persuaded=False,
            attacks_now=False,
        )


def use_inventory_item(player: Player, room: RoomEncounter) -> bool:
    """Prompt player to use/equip an item from their backpack. Returns True if an item was used."""
    if not player.inventory:
        console.print("[dim]Your backpack is empty.[/]")
        return False

    for idx, item in enumerate(player.inventory, start=1):
        console.print(f"  [bold]{idx}.[/] {item.name} ([cyan]{item.kind}[/], power {item.power})")

    choices = [str(i) for i in range(1, len(player.inventory) + 1)] + ["c"]
    pick = Prompt.ask("Choose item number (or 'c' to cancel)", choices=choices, default="c")
    if pick == "c":
        return False

    item = player.inventory.pop(int(pick) - 1)
    if item.kind == "healing":
        bonus = 2 if player.char_class == "Scholar" else 0
        healed = min(player.max_hp - player.hp, item.power + bonus)
        player.hp += healed
        console.print(f"[bold green]Used {item.name} and restored {healed} HP![/]")
    elif item.kind == "weapon":
        player.atk_bonus += item.power
        console.print(f"[bold yellow]Equipped {item.name}! Attack bonus is now +{player.atk_bonus}.[/]")
    else:
        if room.enemy_name and room.enemy_hp > 0:
            room.enemy_hp = max(0, room.enemy_hp - item.power)
            console.print(f"[bold magenta]Unleashed {item.name} for {item.power} arcane damage![/]")
        else:
            healed = min(player.max_hp - player.hp, item.power)
            player.hp += healed
            console.print(f"[bold magenta]{item.name} hums with warmth, restoring {healed} HP.[/]")
    return True


def render_map(px: int, py: int, visited: set[tuple[int, int]]) -> str:
    rows = []
    for y in range(GRID_SIZE):
        cells = []
        for x in range(GRID_SIZE):
            if (x, y) == (px, py):
                cells.append("[bold green]@[/]")
            elif (x, y) == (GRID_SIZE - 1, GRID_SIZE - 1):
                cells.append("[bold yellow]X[/]")
            elif (x, y) in visited:
                cells.append("[dim].[/]")
            else:
                cells.append("[blue]?[/]")
        rows.append(" ".join(cells))
    return "\n".join(rows)


def play() -> None:
    console.print(Panel("[bold cyan]NIX-AI-ROGUELIKE[/]\nChoose your class and reach [bold yellow]X[/] to escape!"))
    console.print("  [bold]1.[/] Warrior (32 HP, +2 ATK, Iron Ration)")
    console.print("  [bold]2.[/] Rogue   (25 HP, 40% Crit, Smoke Bomb)")
    console.print("  [bold]3.[/] Scholar (22 HP, +2 Heal Efficiency, Aether Tome)")
    class_pick = Prompt.ask("Select class", choices=["1", "2", "3"], default="1")
    player = create_player(class_pick)

    px, py = 0, 0
    rooms: dict[tuple[int, int], RoomEncounter] = {(0, 0): generate_room(0, 0, 1, player.char_class)}
    visited = {(0, 0)}

    while player.hp > 0:
        room = rooms[(px, py)]
        bag = ", ".join(i.name for i in player.inventory) or "empty"
        status = (
            f"[bold]{player.char_class}[/] | HP: [bold red]{player.hp}/{player.max_hp}[/] "
            f"| ATK: [yellow]+{player.atk_bonus}[/] | Pos: ({px},{py})\nBag: [cyan]{bag}[/]"
        )
        console.print(Panel(f"{render_map(px, py, visited)}\n\n{status}\n\n[italic]{room.atmosphere}[/]"))

        if room.loot:
            player.inventory.append(room.loot)
            console.print(f"[bold green]Picked up {room.loot.name} ({room.loot.kind}, power {room.loot.power})![/]")
            room.loot = None

        chat_history: list[dict[str, str]] = []
        while room.enemy_name and room.enemy_hp > 0 and player.hp > 0:
            console.print(f"[bold red]{room.enemy_name}[/] blocks your path! (Enemy HP: {room.enemy_hp})")
            act = Prompt.ask(
                r"Action (\[a]ttack, \[t]alk, \[u]se item, \[f]lee)",
                choices=["a", "t", "u", "f"],
                default="a",
            )
            if act == "a":
                base = random.randint(4, 7) + player.atk_bonus
                crit = random.random() < player.crit_chance
                dmg = base * 2 if crit else base
                room.enemy_hp = max(0, room.enemy_hp - dmg)
                tag = " [bold yellow](CRIT!)[/]" if crit else ""
                console.print(f"You strike {room.enemy_name} for [bold]{dmg}[/] damage!{tag}")
                if room.enemy_hp > 0:
                    player.hp = max(0, player.hp - room.enemy_attack)
                    console.print(f"{room.enemy_name} hits back for [red]{room.enemy_attack}[/] damage!")
            elif act == "u":
                use_inventory_item(player, room)
            elif act == "t":
                console.print(f"[dim]Speaking with {room.enemy_name} (type 'done' to step back)[/]")
                while True:
                    pitch = Prompt.ask("[bold cyan]You[/]")
                    if pitch.strip().lower() in {"done", "exit", "bye"}:
                        break
                    with console.status(f"[cyan]{room.enemy_name} considers your words...[/]"):
                        turn = talk_to_creature(
                            room.enemy_name, room.atmosphere, chat_history, pitch, player.char_class
                        )
                    console.print(f"[bold yellow]{room.enemy_name}[/] [dim]({turn.mood})[/]: [italic]\"{turn.reply}\"[/]")
                    if turn.persuaded:
                        console.print(f"[bold green]{room.enemy_name} stands down and lets you pass![/]")
                        room.enemy_hp = 0
                        break
                    if turn.attacks_now:
                        player.hp = max(0, player.hp - room.enemy_attack)
                        console.print(f"[red]{room.enemy_name} lunges mid-conversation for {room.enemy_attack} damage![/]")
                        break
            else:
                console.print("[yellow]You scramble back toward the entrance![/]")
                px = max(0, px - 1)
                break

        if player.hp <= 0:
            console.print("[bold red]You fell in the depths. Game Over![/]")
            return

        if (px, py) == (GRID_SIZE - 1, GRID_SIZE - 1) and room.enemy_hp <= 0:
            console.print(f"[bold gold1]You vanquished {room.enemy_name} and escaped the dungeon! Victory![/]")
            return

        move = Prompt.ask(
            r"Move (w/a/s/d, \[u]se item, or q to quit)",
            choices=["w", "a", "s", "d", "u", "q"],
        )
        if move == "q":
            return
        if move == "u":
            use_inventory_item(player, room)
            continue

        nx, ny = px, py
        if move == "w":
            ny = max(0, py - 1)
        elif move == "s":
            ny = min(GRID_SIZE - 1, py + 1)
        elif move == "a":
            nx = max(0, px - 1)
        elif move == "d":
            nx = min(GRID_SIZE - 1, px + 1)

        px, py = nx, ny
        if (px, py) not in rooms:
            with console.status("[cyan]The Dungeon Master weaves the next chamber...[/]"):
                rooms[(px, py)] = generate_room(px, py, px + py + 1, player.char_class)
        visited.add((px, py))


if __name__ == "__main__":
    play()
