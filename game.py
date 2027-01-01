import os
import random

import ollama
from pydantic import BaseModel, Field, ValidationError
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

MODEL = os.getenv("DM_MODEL", "llama3.2:3b")
GRID_SIZE = 5
console = Console()

LLM_ERRORS = (ollama.ResponseError, ollama.RequestError, ValidationError, OSError, ValueError)


class RoomEncounter(BaseModel):
    atmosphere: str = Field(..., description="1-2 vivid sentences describing the dungeon room.")
    enemy_name: str | None = Field(default=None, description="Monster name, or null if safe.")
    enemy_hp: int = Field(default=0, ge=0, le=25)
    enemy_attack: int = Field(default=0, ge=0, le=6)
    loot_name: str | None = Field(default=None, description="Potion or relic name, or null.")
    heal_amount: int = Field(default=0, ge=0, le=10)


class DialogueTurn(BaseModel):
    reply: str = Field(..., description="1-3 sentence in-character response from the creature.")
    mood: str = Field(..., description="One-word mood: hostile, wary, intrigued, amused, or peaceful.")
    persuaded: bool = Field(..., description="True only if the creature decides to stop fighting and let the player pass.")
    attacks_now: bool = Field(..., description="True if the player insulted or provoked the creature into attacking immediately.")


def generate_room(x: int, y: int, depth: int) -> RoomEncounter:
    """Ask the local Ollama Dungeon Master for a schema-locked room encounter."""
    if (x, y) == (0, 0):
        return RoomEncounter(
            atmosphere="Torchlight flickers across damp flagstones at the dungeon entrance.",
        )
    if (x, y) == (GRID_SIZE - 1, GRID_SIZE - 1):
        return RoomEncounter(
            atmosphere="A towering obsidian altar hums before the exit stairs—guarded by a Wyrm!",
            enemy_name="Obsidian Wyrm",
            enemy_hp=22,
            enemy_attack=5,
            loot_name="Crown of the Deep",
            heal_amount=10,
        )

    prompt = (
        f"Generate a dark-fantasy dungeon encounter for room ({x},{y}) at depth {depth}. "
        "Keep stats balanced: enemy_hp between 6 and 16, enemy_attack between 2 and 4, "
        "and occasional healing loot (heal_amount 3 to 6). Make roughly 30% of rooms empty of enemies."
    )
    try:
        res = ollama.chat(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            format=RoomEncounter.model_json_schema(),
            options={"temperature": 0.7},
        )
        return RoomEncounter.model_validate_json(res["message"]["content"])
    except LLM_ERRORS:
        has_enemy = random.random() < 0.65
        return RoomEncounter(
            atmosphere="Shadows shift along cracked stone walls slick with moisture.",
            enemy_name="Crypt Skeleton" if has_enemy else None,
            enemy_hp=random.randint(7, 13) if has_enemy else 0,
            enemy_attack=3 if has_enemy else 0,
            loot_name="Bitter Tonic" if not has_enemy else None,
            heal_amount=4 if not has_enemy else 0,
        )


def talk_to_creature(
    enemy_name: str,
    atmosphere: str,
    history: list[dict[str, str]],
    player_line: str,
) -> DialogueTurn:
    """Continue a multi-turn in-character conversation with a dungeon creature."""
    system_prompt = (
        f"You are {enemy_name} in a dark-fantasy dungeon ({atmosphere}). "
        "Roleplay naturally in 1-3 vivid sentences. You may answer questions about the dungeon, "
        "demand a riddle/tribute, or banter. Set persuaded=true only when the player genuinely wins you over "
        "or solves your challenge. Set attacks_now=true if the player threatens, mocks, or bores you."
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
    px, py = 0, 0
    hp, max_hp = 25, 25
    rooms: dict[tuple[int, int], RoomEncounter] = {(0, 0): generate_room(0, 0, 1)}
    visited = {(0, 0)}

    console.print(Panel("[bold cyan]NIX-AI-ROGUELIKE[/]\nReach [bold yellow]X[/] to escape!"))

    while hp > 0:
        room = rooms[(px, py)]
        status = f"HP: [bold red]{hp}/{max_hp}[/]  |  Pos: ({px},{py})  |  Model: [cyan]{MODEL}[/]"
        console.print(Panel(f"{render_map(px, py, visited)}\n\n{status}\n\n[italic]{room.atmosphere}[/]"))

        if room.loot_name:
            healed = min(max_hp - hp, room.heal_amount)
            hp += healed
            console.print(f"[bold green]Found {room.loot_name}! Restored {healed} HP.[/]")
            room.loot_name = None

        chat_history: list[dict[str, str]] = []
        while room.enemy_name and room.enemy_hp > 0 and hp > 0:
            console.print(f"[bold red]{room.enemy_name}[/] blocks your path! (Enemy HP: {room.enemy_hp})")
            act = Prompt.ask(r"Action (\[a]ttack, \[t]alk, \[f]lee)", choices=["a", "t", "f"], default="a")
            if act == "a":
                dmg = random.randint(4, 8)
                room.enemy_hp = max(0, room.enemy_hp - dmg)
                console.print(f"You strike {room.enemy_name} for [bold]{dmg}[/] damage!")
                if room.enemy_hp > 0:
                    hp = max(0, hp - room.enemy_attack)
                    console.print(f"{room.enemy_name} hits back for [red]{room.enemy_attack}[/] damage!")
            elif act == "t":
                console.print(f"[dim]Speaking with {room.enemy_name} (type 'done' to step back)[/]")
                while True:
                    pitch = Prompt.ask("[bold cyan]You[/]")
                    if pitch.strip().lower() in {"done", "exit", "bye"}:
                        break
                    with console.status(f"[cyan]{room.enemy_name} considers your words...[/]"):
                        turn = talk_to_creature(room.enemy_name, room.atmosphere, chat_history, pitch)
                    console.print(f"[bold yellow]{room.enemy_name}[/] [dim]({turn.mood})[/]: [italic]\"{turn.reply}\"[/]")
                    if turn.persuaded:
                        console.print(f"[bold green]{room.enemy_name} stands down and lets you pass![/]")
                        room.enemy_hp = 0
                        break
                    if turn.attacks_now:
                        hp = max(0, hp - room.enemy_attack)
                        console.print(f"[red]{room.enemy_name} lunges mid-conversation for {room.enemy_attack} damage![/]")
                        break
            else:
                console.print("[yellow]You scramble back toward the entrance![/]")
                px = max(0, px - 1)
                break

        if hp <= 0:
            console.print("[bold red]You fell in the depths. Game Over![/]")
            return

        if (px, py) == (GRID_SIZE - 1, GRID_SIZE - 1) and room.enemy_hp <= 0:
            console.print("[bold gold1]You defeated the Obsidian Wyrm and escaped the dungeon! Victory![/]")
            return

        move = Prompt.ask("Move (w/a/s/d or q to quit)", choices=["w", "a", "s", "d", "q"])
        if move == "q":
            return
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
                rooms[(px, py)] = generate_room(px, py, px + py + 1)
        visited.add((px, py))


if __name__ == "__main__":
    play()
