# nix-ai-roguelike

[![CI](https://github.com/timgarcia-dev/nix-ai-roguelike/actions/workflows/ci.yml/badge.svg)](https://github.com/timgarcia-dev/nix-ai-roguelike/actions/workflows/ci.yml)

A terminal roguelike dungeon crawler powered by a **Pydantic-constrained Ollama Dungeon Master** inside a reproducible **Nix Flake** sandbox.

## Features

- **Structured LLM Encounters:** Uses Pydantic JSON Schema enforcement (`RoomEncounter` & `NegotiationOutcome`) so local LLMs generate procedural rooms and reactive monster negotiations without breaking game rules.
- **Graceful Offline Fallback:** Automatically falls back to deterministic encounters if the Ollama server is unreachable.
- **Tested & Automated:** Includes `pytest` unit tests and `ruff` linting via GitHub Actions CI.

## Play

```bash
direnv allow
uv run game.py

# Or choose a specific local model:
DM_MODEL=qwen-chat uv run game.py
```
