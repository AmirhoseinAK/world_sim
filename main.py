"""Entry point."""
from __future__ import annotations

from rich.console import Console
from rich.panel import Panel

from core.config import load_config
from core.game_loop import GameLoop

console = Console()


def main() -> None:
    console.print(Panel.fit("[bold cyan]World Sim[/bold cyan]", border_style="cyan"))
    cfg = load_config()
    console.print(f"[green]OK[/green] Model: {cfg.llm.model}")

    try:
        GameLoop(cfg).run()
    except KeyboardInterrupt:
        console.print("\n[dim]Interrupted.[/dim]")


if __name__ == "__main__":
    main()