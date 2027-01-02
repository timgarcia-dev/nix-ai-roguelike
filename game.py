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
    name: str = Field(..., description="Short theme-appropriate item name.")
    kind: Literal["healing", "weapon", "relic"] = Field(default="healing")
    power: int = Field(default=4, ge=1, le=12, description="Heal HP, +ATK bonus, or relic burst damage.")
    effect: Literal["none", "vampiric", "stunning", "silver_tongue", "piercing"] = Field(
        default="none",
        description="Special perk: vampiric (heals on hit), stunning (chance to skip enemy turn), silver_tongue (easier persuasion), piercing (bonus crit damage), or none.",
    )


class RoomEncounter(BaseModel):
    atmosphere: str = Field(..., description="1-2 vivid sentences describing the room matching the chosen theme.")
    enemy_name: str | None = Field(default=None, description="Theme-appropriate enemy name, or null if safe.")
    enemy_hp: int = Field(default=0, ge=0, le=35)
    enemy_attack: int = Field(default=0, ge=0, le=7)
    loot: LootItem | None = Field(default=None, description="Optional theme-appropriate item found in the room.")


class DialogueTurn(BaseModel):
    reply: str = Field(..., description="1-3 sentence in-character response matching the dungeon theme.")
    mood: str = Field(..., description="One-word mood: hostile, wary, intrigued, amused, or peaceful.")
    persuaded: bool = Field(..., description="True only if the creature decides to stop fighting and let the player pass.")
    attacks_now: bool = Field(..., description="True if the player insulted or provoked the creature into attacking immediately.")


class Player(BaseModel):
    char_class: str
    hp: int
    max_hp: int
    atk_bonus: int
    crit_chance: float
    equipped_weapon: LootItem | None = None
    inventory: list[LootItem] = Field(default_factory=list)


CLASSES: dict[str, dict] = {
    "1": {
        "char_class": "Warrior",
        "hp": 32,
        "max_hp": 32,
        "atk_bonus": 2,
        "crit_chance": 0.15,
        "starter": LootItem(name="Field Ration", kind="healing", power=6),
    },
    "2": {
        "char_class": "Rogue",
        "hp": 25,
        "max_hp": 25,
        "atk_bonus": 1,
        "crit_chance": 0.40,
        "starter": LootItem(name="Flash Grenade", kind="relic", power=8),
    },
    "3": {
        "char_class": "Scholar",
        "hp": 22,
        "max_hp": 22,
        "atk_bonus": 0,
        "crit_chance": 0.20,
        "starter": LootItem(name="Arcane Surge", kind="relic", power=10),
    },
}


class ArchetypeSpec(BaseModel):
    title: str = Field(..., description="Theme-specific class name (2-3 words max).")
    starter_item: str = Field(..., description="Theme-specific starter item name (2-3 words max).")


class ThemeArchetypes(BaseModel):
    bruiser: ArchetypeSpec = Field(..., description="Tanky frontline fighter archetype.")
    trickster: ArchetypeSpec = Field(..., description="Stealthy high-crit agile archetype.")
    mystic: ArchetypeSpec = Field(..., description="Tech/magic scholar healer archetype.")


def generate_theme_archetypes(theme: str) -> dict[str, dict]:
    """Generate theme-matched class titles and starter items while keeping balanced stat presets."""
    specs = {k: {**v, "starter": v["starter"].model_copy()} for k, v in CLASSES.items()}
    if theme.strip().lower() in {"", "classic"}:
        return specs

    world_theme = describe_theme(theme)
    prompt = (
        f"Create 3 playable character class titles and matching starter item names for a '{world_theme}' roguelike: "
        "1) bruiser (heavy frontline fighter, healing item), "
        "2) trickster (agile stealth/crit specialist, offensive gadget/relic), "
        "3) mystic (scholar/tech/magic specialist, burst/support relic). Keep names punchy (1-3 words)."
    )
    try:
        res = ollama.chat(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            format=ThemeArchetypes.model_json_schema(),
            options={"temperature": 0.6},
        )
        parsed = ThemeArchetypes.model_validate_json(res["message"]["content"])
        mapping = [("1", parsed.bruiser), ("2", parsed.trickster), ("3", parsed.mystic)]
        for key, arch in mapping:
            if arch.title.strip():
                specs[key]["char_class"] = arch.title.strip()
            if arch.starter_item.strip():
                specs[key]["starter"].name = arch.starter_item.strip()
    except LLM_ERRORS:
        pass
    return specs


def create_player(choice: str, class_table: dict[str, dict] | None = None) -> Player:
    table = class_table or CLASSES
    spec = table.get(choice, table["1"])
    return Player(
        char_class=spec["char_class"],
        hp=spec["hp"],
        max_hp=spec["max_hp"],
        atk_bonus=spec["atk_bonus"],
        crit_chance=spec["crit_chance"],
        inventory=[spec["starter"].model_copy()],
    )


def describe_theme(theme: str) -> str:
    """Normalize 'classic' into a rich dark-fantasy D&D prompt, or pass custom user themes straight through."""
    cleaned = theme.strip()
    if not cleaned or cleaned.lower() == "classic":
        return "classic D&D dark-fantasy dungeon (skeletons, goblins, liches, potions, enchanted swords)"
    return cleaned


class ThemeFlavor(BaseModel):
    attack_verb: str = Field(
        default="strike",
        description="Single lowercase action verb matching the theme (e.g. slash, blast, hack, smite).",
    )


def generate_theme_flavor(theme: str) -> ThemeFlavor:
    """Generate a single theme-matched combat verb at world creation."""
    world_theme = describe_theme(theme)
    if theme.strip().lower() in {"", "classic"}:
        return ThemeFlavor(attack_verb="strike")
    prompt = (
        f"Give ONE single lowercase combat attack verb that fits a '{world_theme}' setting "
        "(for example: slash, blast, hack, shoot, punch, hex). Return only one word."
    )
    try:
        res = ollama.chat(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            format=ThemeFlavor.model_json_schema(),
            options={"temperature": 0.4},
        )
        flavor = ThemeFlavor.model_validate_json(res["message"]["content"])
        word = "".join(ch for ch in flavor.attack_verb.strip().lower() if ch.isalpha())
        return ThemeFlavor(attack_verb=word or "strike")
    except LLM_ERRORS:
        return ThemeFlavor(attack_verb="strike")


def generate_room(
    x: int,
    y: int,
    depth: int,
    char_class: str = "Warrior",
    theme: str = "classic",
) -> RoomEncounter:
    """Ask the local Ollama Dungeon Master for a schema-locked, theme-matched room or final boss encounter."""
    world_theme = describe_theme(theme)
    is_boss = (x, y) == (GRID_SIZE - 1, GRID_SIZE - 1)

    if (x, y) == (0, 0):
        if theme.strip().lower() in {"", "classic"}:
            return RoomEncounter(
                atmosphere="Torchlight flickers across damp flagstones at the dungeon entrance.",
            )
        prompt = (
            f"Write a 1-2 sentence starting entrance description for a roguelike set in this theme: {world_theme}. "
            "Set enemy_name=null, enemy_hp=0, enemy_attack=0, and loot=null."
        )
    elif is_boss:
        prompt = (
            f"Create an epic FINAL BOSS guarding the exit in a '{world_theme}' setting against a {char_class}. "
            "Set enemy_hp between 22 and 28, enemy_attack between 4 and 6, and loot to a legendary theme-fitting relic."
        )
    else:
        prompt = (
            f"Generate a roguelike room encounter for sector ({x},{y}) at depth {depth} in a '{world_theme}' setting. "
            "Every detail (atmosphere, enemy_name, loot name) MUST fit the theme. "
            "Keep stats balanced: enemy_hp between 6 and 16, enemy_attack between 2 and 4. "
            "Include occasional loot (kind='healing' with power 4-7, or kind='weapon'/'relic' with power 2-5 and a fitting effect like vampiric, stunning, silver_tongue, or piercing). "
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
        if (x, y) == (0, 0):
            encounter.enemy_name = None
            encounter.enemy_hp = 0
            encounter.enemy_attack = 0
        elif is_boss and not encounter.enemy_name:
            encounter.enemy_name = "Dread Overseer"
            encounter.enemy_hp = 24
            encounter.enemy_attack = 5
        return encounter
    except LLM_ERRORS:
        if (x, y) == (0, 0):
            return RoomEncounter(atmosphere="You step across the threshold into an uncharted frontier.")
        if is_boss:
            return RoomEncounter(
                atmosphere="A towering obsidian altar hums before the exit—guarded by a Wyrm!",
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
    theme: str = "classic",
) -> DialogueTurn:
    """Continue a multi-turn in-character conversation matching the world theme."""
    world_theme = describe_theme(theme)
    charm_note = (
        " The player carries an aura of uncanny silver-tongued influence—be noticeably more receptive to clever arguments."
        if "silver_tongue" in player_line
        else ""
    )
    clean_line = player_line.replace(" [silver_tongue]", "")
    system_prompt = (
        f"You are {enemy_name} in a '{world_theme}' setting ({atmosphere}). "
        f"You are speaking to a {char_class}. Roleplay naturally in 1-3 vivid sentences matching the genre.{charm_note} "
        "Set persuaded=true only when the player genuinely wins you over or solves your challenge. "
        "Set attacks_now=true if the player threatens, mocks, or bores you."
    )
    messages = [{"role": "system", "content": system_prompt}, *history, {"role": "user", "content": clean_line}]
    try:
        res = ollama.chat(
            model=MODEL,
            messages=messages,
            format=DialogueTurn.model_json_schema(),
            options={"temperature": 0.75},
        )
        turn = DialogueTurn.model_validate_json(res["message"]["content"])
        history.append({"role": "user", "content": clean_line})
        history.append({"role": "assistant", "content": turn.reply})
        return turn
    except LLM_ERRORS:
        return DialogueTurn(
            reply=f"{enemy_name} eyes you silently.",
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
        bonus = 2 if player.max_hp == 22 else 0
        healed = min(player.max_hp - player.hp, item.power + bonus)
        player.hp += healed
        console.print(f"[bold green]Used {item.name} and restored {healed} HP![/]")
    elif item.kind == "weapon":
        player.atk_bonus += item.power
        console.print(f"[bold yellow]Equipped {item.name}! Attack bonus is now +{player.atk_bonus}.[/]")
    else:
        if room.enemy_name and room.enemy_hp > 0:
            room.enemy_hp = max(0, room.enemy_hp - item.power)
            console.print(f"[bold magenta]Unleashed {item.name} for {item.power} burst damage![/]")
        else:
            healed = min(player.max_hp - player.hp, item.power)
            player.hp += healed
            console.print(f"[bold magenta]{item.name} hums with energy, restoring {healed} HP.[/]")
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
    console.print(
        Panel(
            "[bold cyan]NIX-AI-ROGUELIKE[/]\n"
            "Enter a world theme (e.g. [italic]classic[/], [italic]cyberpunk space station[/], "
            "[italic]haunted pirate ship[/], [italic]underwater laboratory[/])\n"
            "and reach [bold yellow]X[/] to escape!"
        )
    )
    theme = Prompt.ask("World theme / seed", default="classic")

    with console.status(f"[cyan]Generating '{theme}' classes & world...[/]"):
        class_table = generate_theme_archetypes(theme)
        flavor = generate_theme_flavor(theme)

    c1, c2, c3 = class_table["1"], class_table["2"], class_table["3"]
    console.print(f"  [bold]1.[/] {c1['char_class']} (32 HP, +2 ATK, {c1['starter'].name})")
    console.print(f"  [bold]2.[/] {c2['char_class']} (25 HP, 40% Crit, {c2['starter'].name})")
    console.print(f"  [bold]3.[/] {c3['char_class']} (22 HP, +2 Heal Efficiency, {c3['starter'].name})")
    class_pick = Prompt.ask("Select class", choices=["1", "2", "3"], default="1")
    player = create_player(class_pick, class_table)

    px, py = 0, 0
    with console.status(f"[cyan]Weaving entrance to '{theme}'...[/]"):
        rooms: dict[tuple[int, int], RoomEncounter] = {(0, 0): generate_room(0, 0, 1, player.char_class, theme)}
    visited = {(0, 0)}

    while player.hp > 0:
        room = rooms[(px, py)]
        bag = ", ".join(i.name for i in player.inventory) or "empty"
        status = (
            f"[bold]{player.char_class}[/] | Theme: [magenta]{theme}[/] | "
            f"HP: [bold red]{player.hp}/{player.max_hp}[/] | ATK: [yellow]+{player.atk_bonus}[/] | Pos: ({px},{py})\n"
            f"Bag: [cyan]{bag}[/]"
        )
        console.print(Panel(f"{render_map(px, py, visited)}\n\n{status}\n\n[italic]{room.atmosphere}[/]"))

        if room.loot:
            item = room.loot
            fx = f", {item.effect}" if item.effect != "none" else ""
            if item.kind == "weapon" and (
                player.equipped_weapon is None or item.power > player.equipped_weapon.power
            ):
                if player.equipped_weapon:
                    player.atk_bonus -= player.equipped_weapon.power
                player.equipped_weapon = item
                player.atk_bonus += item.power
                console.print(f"[bold yellow]Equipped {item.name} (+{item.power} ATK{fx})![/]")
            else:
                player.inventory.append(item)
                console.print(f"[bold green]Picked up {item.name} ({item.kind}, power {item.power}{fx})![/]")
            room.loot = None

        chat_history: list[dict[str, str]] = []
        while room.enemy_name and room.enemy_hp > 0 and player.hp > 0:
            console.print(f"[bold red]{room.enemy_name}[/] blocks your path! (Enemy HP: {room.enemy_hp})")
            verb = flavor.attack_verb
            attack_label = f"\\[a]{verb[1:]}" if verb.startswith("a") and len(verb) > 1 else f"\\[a] ({verb})"
            act = Prompt.ask(
                f"Action ({attack_label}, \\[t]alk, \\[u]se item, \\[f]lee)",
                choices=["a", "t", "u", "f"],
                default="a",
            )
            if act == "a":
                w_fx = player.equipped_weapon.effect if player.equipped_weapon else "none"
                base = random.randint(4, 7) + player.atk_bonus
                crit = random.random() < player.crit_chance
                dmg = (base * 2 + (3 if w_fx == "piercing" else 0)) if crit else base
                room.enemy_hp = max(0, room.enemy_hp - dmg)
                tag = " [bold yellow](CRIT!)[/]" if crit else ""
                console.print(f"You {flavor.attack_verb} {room.enemy_name} for [bold]{dmg}[/] damage!{tag}")
                if w_fx == "vampiric" and player.hp < player.max_hp:
                    healed = min(2, player.max_hp - player.hp)
                    player.hp += healed
                    console.print(f"[green]Vampiric drain restores {healed} HP![/]")
                if room.enemy_hp > 0:
                    if w_fx == "stunning" and random.random() < 0.35:
                        console.print(f"[cyan]{room.enemy_name} is stunned and loses its turn![/]")
                    else:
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
                        has_charm = any(i.effect == "silver_tongue" for i in player.inventory) or (
                            player.equipped_weapon is not None and player.equipped_weapon.effect == "silver_tongue"
                        )
                        tagged_pitch = f"{pitch} [silver_tongue]" if has_charm else pitch
                        turn = talk_to_creature(
                            room.enemy_name, room.atmosphere, chat_history, tagged_pitch, player.char_class, theme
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
            console.print(f"[bold gold1]You vanquished {room.enemy_name} and escaped! Victory![/]")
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
                rooms[(px, py)] = generate_room(px, py, px + py + 1, player.char_class, theme)
        visited.add((px, py))


if __name__ == "__main__":
    play()
