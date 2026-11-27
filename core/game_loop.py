"""Interactive game loop."""
from __future__ import annotations

from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

from .config import AppConfig
from .game_state import GameState, skill_stage
from .llm_client import LLMClient
from .prompt_builder import (
    build_biography_prompt,
    build_chronicle_prompt,
    build_opening_prompt,
    build_system_prompt,
    build_turn_prompt,
    get_biography_system_prompt,
    get_chronicle_system_prompt,
)
from .random_gen import generate_character
from .response_parser import parse_response

console = Console()

HELP_TEXT = """[bold]Commands:[/bold]
  [cyan]/stats[/cyan]         Show full state
  [cyan]/history[/cyan]       Show recent events
  [cyan]/chronicle[/cyan]     Show compressed chronicle of past years
  [cyan]/save <name>[/cyan]   Save game
  [cyan]/load <name>[/cyan]   Load game
  [cyan]/timeskip <d>[/cyan]  Skip time forward (e.g. /timeskip 2 years)
  [cyan]/help[/cyan]          Show this help
  [cyan]/quit[/cyan]          Exit
Anything else is treated as your action in the game.
"""


class GameLoop:
    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.llm = LLMClient(cfg.llm)
        self.save_dir = Path(cfg.game.save_dir)
        self.save_dir.mkdir(parents=True, exist_ok=True)
        self.state: GameState | None = None

    def run(self) -> None:
        self._start_new_game()
        self._main_loop()

    def _start_new_game(self) -> None:
        profile = generate_character()
        self.state = GameState(
            country=profile["country"],
            gender=profile["gender"],
            family_wealth=profile["family_wealth"],
            family_type=profile["family_type"],
            age=0,
            max_history=self.cfg.game.max_history,
            language=self.cfg.game.language,
        )
        console.print(
            Panel.fit(
                f"[bold cyan]A new life begins[/bold cyan]\n"
                f"Country: {self.state.country}\n"
                f"Gender: {self.state.gender}\n"
                f"Family: {self.state.family_type}, {self.state.family_wealth}",
                border_style="cyan",
            )
        )
        console.print("[yellow]Narrating birth...[/yellow]")
        self._call_llm_and_apply(build_opening_prompt(self.state))
        self._show_state_brief()

    def _main_loop(self) -> None:
        while True:
            if self.state and not self.state.alive:
                if not self.state.biography:
                    self._generate_biography_now()
                console.print("[red]You have died.[/red]")
                again = Prompt.ask("Play again? [y/N]", default="n").lower()
                if again == "y":
                    self._start_new_game()
                    continue
                return

            try:
                user_input = Prompt.ask("[bold green]>[/bold green]").strip()
            except (EOFError, KeyboardInterrupt):
                console.print("\nGoodbye.")
                return

            if not user_input:
                continue
            if user_input.startswith("/"):
                if self._handle_command(user_input):
                    continue
                return
            if not self.state:
                continue

            force_event = self.state.should_trigger_event()
            self._call_llm_and_apply(
                build_turn_prompt(self.state, user_input, force_event=force_event),
                event_was_forced=force_event,
            )
            self._show_state_brief()

    def _handle_command(self, cmd: str) -> bool:
        parts = cmd.split(maxsplit=1)
        name = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else ""

        if name == "/quit":
            return False
        if name == "/help":
            console.print(HELP_TEXT)
            return True
        if name == "/stats":
            self._show_state_full()
            return True
        if name == "/history":
            self._show_history()
            return True
        if name == "/chronicle":
            self._show_chronicle()
            return True
        if name == "/save":
            if not arg:
                console.print("[red]Usage: /save <name>[/red]")
            elif self.state:
                path = self.save_dir / f"{arg}.json"
                self.state.save(path)
                console.print(f"[green]Saved to {path}[/green]")
            return True
        if name == "/load":
            path = self.save_dir / f"{arg}.json"
            if not arg or not path.exists():
                console.print(f"[red]Save not found: {path}[/red]")
            else:
                self.state = GameState.load(path)
                console.print(f"[green]Loaded from {path}[/green]")
                self._show_state_brief()
            return True
        if name == "/timeskip":
            duration = arg or "a few years"
            if self.state:
                force_event = self.state.should_trigger_event()
                self._call_llm_and_apply(
                    f"Narrate what happens over the next {duration}. "
                    f"Advance the age accordingly (up to the full amount "
                    f"implied).",
                    event_was_forced=force_event,
                )
            return True
        console.print(f"[red]Unknown command: {name}. Try /help[/red]")
        return True

    def _call_llm_and_apply(
        self, user_prompt: str, event_was_forced: bool = False
    ) -> None:
        if not self.state:
            return
        try:
            raw = self.llm.chat(build_system_prompt(self.state), user_prompt)
        except Exception as e:
            console.print(f"[red]LLM error:[/red] {e}")
            return

        narrative, delta = parse_response(raw)
        console.print(Panel(narrative or "(no narrative)", border_style="blue"))

        was_alive = self.state.alive
        self.state.apply_delta(delta, event_was_forced=event_was_forced)

        if was_alive and not self.state.alive:
            console.print("[yellow]Narrating final moments...[/yellow]")
            try:
                death_raw = self.llm.chat(
                    build_system_prompt(self.state),
                    f"The character has just died at age {self.state.age}. "
                    f"If the player narrated a timeskip to a later age, "
                    f"they did not survive to its end. "
                    f"Narrate the final moments in 2-4 sentences, in "
                    f"second person. Do not emit a JSON block.",
                )
                death_narrative, _ = parse_response(death_raw)
                console.print(Panel(death_narrative, border_style="red"))
            except Exception as e:
                console.print(f"[red]Death narration error:[/red] {e}")

            console.print("[yellow]Writing biography...[/yellow]")
            try:
                bio_raw = self.llm.chat(
                    get_biography_system_prompt(self.state),
                    build_biography_prompt(self.state),
                )
                self.state.biography = bio_raw.strip()
                console.print(
                    Panel(
                        self.state.biography,
                        title="Life Biography",
                        border_style="magenta",
                    )
                )
            except Exception as e:
                console.print(f"[red]Biography error:[/red] {e}")

        if self.state.alive:
            self._maybe_summarize_chronicle()

    def _generate_biography_now(self) -> None:
        if not self.state:
            return
        console.print("[yellow]Writing biography...[/yellow]")
        try:
            bio_raw = self.llm.chat(
                get_biography_system_prompt(self.state),
                build_biography_prompt(self.state),
            )
            self.state.biography = bio_raw.strip()
            console.print(
                Panel(
                    self.state.biography,
                    title="Life Biography",
                    border_style="magenta",
                )
            )
        except Exception as e:
            console.print(f"[red]Biography error:[/red] {e}")

    def _maybe_summarize_chronicle(self, max_attempts: int = 3) -> None:
        if not self.state:
            return
        attempts = 0
        while self.state.needs_chronicle_update() and attempts < max_attempts:
            try:
                events_text = self.state.peek_oldest()
                chronicle_raw = self.llm.chat(
                    get_chronicle_system_prompt(self.state),
                    build_chronicle_prompt(self.state, events_text),
                )
                self.state.commit_chronicle(chronicle_raw)
                attempts += 1
            except Exception:
                break

    def _show_state_brief(self) -> None:
        if not self.state:
            return
        s = self.state
        console.print(
            f"[dim]Age {s.age} | Health {s.health:.0f} | "
            f"Money ${s.money:,.0f} | Job: {s.job} | Turn {s.turn}[/dim]"
        )

    def _show_state_full(self) -> None:
        if not self.state:
            return
        s = self.state
        lines = [
            f"[bold]Name:[/bold] {s.name} ({s.gender})",
            f"[bold]Age:[/bold] {s.age}",
            f"[bold]Country/City:[/bold] {s.country} / {s.city}",
            f"[bold]Family:[/bold] {s.family_type}, {s.family_wealth}",
            f"[bold]Health:[/bold] {s.health:.0f}",
            f"[bold]Money:[/bold] ${s.money:,.0f}",
            f"[bold]Job:[/bold] {s.job}",
            f"[bold]Income:[/bold] ${s.income_yearly:,.0f}/yr",
            f"[bold]Expenses:[/bold] ${s.expenses_yearly:,.0f}/yr",
            f"[bold]Alive:[/bold] {s.alive}",
            f"[bold]Turn:[/bold] {s.turn}",
            "",
            "[bold]Relationships:[/bold]",
        ]
        if s.relationships:
            for key, info in s.relationships.items():
                lines.append(
                    f"  {info.get('name', key)} "
                    f"({info.get('type', '')}): {info.get('level', 0):+d}"
                )
        else:
            lines.append("  (none yet)")

        lines.append("")
        lines.append("[bold]Skills:[/bold]")
        if s.skills:
            for key, info in s.skills.items():
                name = info.get("name", key)
                level = int(info.get("level", 0))
                lines.append(f"  {name} ({skill_stage(level)}, {level}/100)")
        else:
            lines.append("  (none yet)")

        lines.append("")
        lines.append("[bold]Education:[/bold]")
        if s.education:
            for key, info in s.education.items():
                name = info.get("name", key)
                status = info.get("status", "")
                year = info.get("year")
                year_part = f" ({year})" if year else ""
                lines.append(f"  {name} — {status}{year_part}")
        else:
            lines.append("  (none yet)")

        lines.append("")
        lines.append("[bold]Chronicle:[/bold]")
        if s.chronicle:
            for i, c in enumerate(s.chronicle, 1):
                lines.append(f"  [Era {i}] {c}")
        else:
            lines.append("  (none yet)")

        console.print(Panel("\n".join(lines), title="Full State", border_style="green"))

    def _show_history(self) -> None:
        if not self.state or not self.state.history:
            console.print("[dim](no history yet)[/dim]")
            return
        lines = [f"{i+1}. {h}" for i, h in enumerate(self.state.history)]
        console.print(Panel("\n".join(lines), title="History", border_style="green"))

    def _show_chronicle(self) -> None:
        if not self.state or not self.state.chronicle:
            console.print("[dim](no chronicle yet)[/dim]")
            return
        lines = [f"[Era {i}] {c}" for i, c in enumerate(self.state.chronicle, 1)]
        console.print(
            Panel("\n\n".join(lines), title="Chronicle", border_style="cyan")
        )