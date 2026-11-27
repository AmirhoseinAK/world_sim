"""Streamlit GUI for World Sim."""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from core.config import LLMConfig, load_config
from core.game_state import GameState, skill_stage
from core.i18n import t, t_country, t_value
from core.llm_client import LLMClient
from core.prompt_builder import (
    build_biography_prompt,
    build_chronicle_prompt,
    build_opening_prompt,
    build_system_prompt,
    build_turn_prompt,
    get_biography_system_prompt,
    get_chronicle_system_prompt,
)
from core.random_gen import generate_character
from core.response_parser import parse_response

PROJECT_ROOT = Path(__file__).resolve().parent
SETTINGS_FILE = PROJECT_ROOT / "gui_settings.json"
SAVE_DIR = PROJECT_ROOT / "saves"
SAVE_DIR.mkdir(exist_ok=True)

LANG_OPTIONS = ["en", "fa"]
LANG_LABELS = {"en": "English", "fa": "فارسی"}

st.set_page_config(page_title="World Sim", page_icon="🌍", layout="wide")


def _load_initial_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            data = json.loads(SETTINGS_FILE.read_text("utf-8"))
            data.setdefault("language", "en")
            return data
        except Exception:
            pass
    try:
        cfg = load_config()
        return {
            "base_url": cfg.llm.base_url,
            "api_key": cfg.llm.api_key,
            "model": cfg.llm.model,
            "temperature": cfg.llm.temperature,
            "max_tokens": cfg.llm.max_tokens,
            "language": getattr(cfg.game, "language", "en"),
        }
    except Exception:
        return {
            "base_url": "https://api.avalai.ir/v1",
            "api_key": "",
            "model": "gemini-3.6-flash",
            "temperature": 0.8,
            "max_tokens": 2000,
            "language": "en",
        }


def _init_session() -> None:
    if "settings" not in st.session_state:
        st.session_state.settings = _load_initial_settings()
    if "state" not in st.session_state:
        st.session_state.state = None
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "lang_selector" not in st.session_state:
        st.session_state.lang_selector = st.session_state.settings.get(
            "language", "en"
        )


def _save_settings() -> None:
    SETTINGS_FILE.write_text(
        json.dumps(st.session_state.settings, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _build_llm() -> LLMClient:
    s = st.session_state.settings
    return LLMClient(
        LLMConfig(
            base_url=s["base_url"],
            api_key=s["api_key"],
            model=s["model"],
            temperature=s["temperature"],
            max_tokens=s["max_tokens"],
        )
    )


def _get_max_history() -> int:
    try:
        return load_config().game.max_history
    except Exception:
        return 20


def _lang() -> str:
    if st.session_state.state:
        return st.session_state.state.language
    return st.session_state.settings.get("language", "en")


def _maybe_summarize_chronicle(
    state: GameState, llm: LLMClient, max_attempts: int = 3
) -> None:
    """Compress old history into chronicle entries."""
    attempts = 0
    while state.needs_chronicle_update() and attempts < max_attempts:
        try:
            events_text = state.peek_oldest()
            chronicle_raw = llm.chat(
                get_chronicle_system_prompt(state),
                build_chronicle_prompt(state, events_text),
            )
            state.commit_chronicle(chronicle_raw)
            attempts += 1
        except Exception:
            break


_init_session()


# ---------- Sidebar ----------
with st.sidebar:
    st.title(t("app_title", _lang()))

    # --- Language selector ---
    st.selectbox(
        t("language_label", _lang()),
        LANG_OPTIONS,
        key="lang_selector",
        format_func=lambda x: LANG_LABELS[x],
    )
    selected_lang = st.session_state.lang_selector
    if st.session_state.state is not None:
        st.session_state.state.language = selected_lang
    st.session_state.settings["language"] = selected_lang

    st.divider()

    # --- API settings ---
    with st.expander(
        t("api_settings", selected_lang),
        expanded=st.session_state.state is None,
    ):
        s = st.session_state.settings
        s["base_url"] = st.text_input(
            t("base_url", selected_lang), value=s["base_url"]
        )
        s["api_key"] = st.text_input(
            t("api_key", selected_lang), value=s["api_key"], type="password"
        )
        s["model"] = st.text_input(
            t("model", selected_lang), value=s["model"]
        )
        s["temperature"] = st.slider(
            t("temperature", selected_lang),
            0.0, 1.5, float(s["temperature"]), 0.1,
        )
        s["max_tokens"] = st.number_input(
            t("max_tokens", selected_lang),
            200, 8000, int(s["max_tokens"]), 100,
        )
        if st.button(
            t("save_settings", selected_lang), use_container_width=True
        ):
            _save_settings()
            st.success(t("settings_saved", selected_lang))

    st.divider()

    # --- Save / Load ---
    st.subheader(t("save_load", selected_lang))

    save_name = st.text_input(
        t("save_as", selected_lang), value="game1", key="new_save_name"
    )
    if st.button(
        t("save_current", selected_lang),
        use_container_width=True,
        disabled=st.session_state.state is None,
    ):
        if st.session_state.state:
            path = SAVE_DIR / f"{save_name}.json"
            st.session_state.state.chat_messages = st.session_state.messages
            st.session_state.state.save(path)
            st.toast(t("saved_to", selected_lang, name=path.name))
            st.rerun()

    existing_saves = sorted(p.stem for p in SAVE_DIR.glob("*.json"))
    if existing_saves:
        load_choice = st.selectbox(
            t("load_saved", selected_lang), existing_saves, key="load_choice"
        )
        if st.button(t("load", selected_lang), use_container_width=True):
            path = SAVE_DIR / f"{load_choice}.json"
            try:
                loaded = GameState.load(path)
                st.session_state.state = loaded
                st.session_state.lang_selector = loaded.language
                if loaded.chat_messages:
                    st.session_state.messages = loaded.chat_messages
                else:
                    st.session_state.messages = [
                        {"role": "narrator", "content": f"*Loaded: {load_choice}*"}
                    ]
                st.toast(t("loaded", selected_lang, name=load_choice))
                st.rerun()
            except Exception as e:
                st.error(t("load_failed", selected_lang, error=str(e)))
    else:
        st.caption(t("no_saves", selected_lang))

    if st.button(
        t("new_life", selected_lang),
        use_container_width=True,
        type="secondary",
    ):
        st.session_state.state = None
        st.session_state.messages = []
        st.rerun()

    st.divider()

    # --- Character panel ---
    state: GameState | None = st.session_state.state
    lang_now = selected_lang
    if state:
        st.subheader(t("character", lang_now))
        c1, c2, c3 = st.columns(3)
        c1.metric(t("age", lang_now), state.age)
        c2.metric(t("health", lang_now), f"{state.health:.0f}")
        c3.metric(
            t("money", lang_now),
            f"${state.money:,.0f}",
            help=t("money_help", lang_now, value=state.money),
        )

        st.caption(
            f"👤 {t('lbl_name', lang_now)}: {state.name} "
            f"({t_value(state.gender, lang_now)})"
        )
        st.caption(
            f"📍 {t('lbl_location', lang_now)}: {state.city}, "
            f"{t_country(state.country, lang_now)}"
        )
        st.caption(
            f"👨‍👩‍👧 {t('lbl_family', lang_now)}: "
            f"{t_value(state.family_type, lang_now)} · "
            f"{t_value(state.family_wealth, lang_now)}"
        )
        st.caption(
            f"💼 {t('lbl_job', lang_now)}: "
            f"{t_value(state.job, lang_now)}"
        )
        if state.income_yearly or state.expenses_yearly:
            st.caption(
                t(
                    "income_line",
                    lang_now,
                    income=state.income_yearly,
                    expenses=state.expenses_yearly,
                )
            )
        st.caption(f"⏱ {t('lbl_turn', lang_now)} {state.turn}")

        # --- Relationships ---
        if state.relationships:
            st.markdown(f"**{t('relationships', lang_now)}**")
            for key, info in state.relationships.items():
                level = int(info.get("level", 0))
                name = info.get("name", key)
                rtype = info.get("type", "")
                filled = max(0, min(10, round((level + 100) / 20)))
                bar = "█" * filled + "░" * (10 - filled)
                st.markdown(
                    f"`{bar}` **{name}** "
                    f"({t_value(rtype, lang_now)}) — {level:+d}"
                )

        # --- Skills ---
        st.markdown(f"**{t('skills', lang_now)}**")
        if state.skills:
            for key, info in state.skills.items():
                name = info.get("name", key)
                level = int(info.get("level", 0))
                stage_key = f"stage_{skill_stage(level)}"
                stage = t(stage_key, lang_now)
                filled = max(0, min(10, round(level / 10)))
                bar = "█" * filled + "░" * (10 - filled)
                st.markdown(
                    f"`{bar}` **{name}** — {stage} ({level}/100)"
                )
        else:
            st.caption(t("no_skills", lang_now))

        # --- Education ---
        st.markdown(f"**{t('education', lang_now)}**")
        if state.education:
            for key, info in state.education.items():
                name = info.get("name", key)
                status = info.get("status", "")
                status_disp = t(f"status_{status}", lang_now)
                year = info.get("year")
                year_part = f" ({year})" if year else ""
                st.markdown(f"- **{name}** — {status_disp}{year_part}")
        else:
            st.caption(t("no_education", lang_now))

        with st.expander(t("history", lang_now)):
            if state.history:
                for i, h in enumerate(state.history, 1):
                    st.write(f"{i}. {h}")
            else:
                st.caption(t("no_events", lang_now))

        with st.expander(t("chronicle", lang_now)):
            if state.chronicle:
                for i, c in enumerate(state.chronicle, 1):
                    st.markdown(f"**[Era {i}]** {c}")
            else:
                st.caption(t("no_chronicle", lang_now))
    else:
        st.info(t("configure_first", lang_now))


# ---------- Main area ----------
def _start_new_game() -> None:
    s = st.session_state.settings
    lang_now = selected_lang
    if not s["api_key"]:
        st.error(t("enter_api_key", lang_now))
        return

    profile = generate_character()
    state = GameState(
        country=profile["country"],
        gender=profile["gender"],
        family_wealth=profile["family_wealth"],
        family_type=profile["family_type"],
        max_history=_get_max_history(),
        language=lang_now,
    )

    llm = _build_llm()
    with st.spinner(t("narrating_birth", lang_now)):
        try:
            raw = llm.chat(build_system_prompt(state), build_opening_prompt(state))
        except Exception as e:
            st.error(t("llm_error", lang_now, error=str(e)))
            return
        narrative, delta = parse_response(raw)
        state.apply_delta(delta)

    st.session_state.state = state
    st.session_state.messages = [{"role": "narrator", "content": narrative}]
    st.rerun()


if st.session_state.state is None:
    lang_now = _lang()
    st.title(t("welcome_title", lang_now))
    st.write(t("welcome_text", lang_now))
    st.info(t("welcome_info", lang_now))
    if st.button(
        t("start_new_life", lang_now),
        type="primary",
        use_container_width=True,
    ):
        _start_new_game()
else:
    for msg in st.session_state.messages:
        if msg["role"] == "narrator":
            with st.chat_message("assistant", avatar="📖"):
                st.markdown(msg["content"])
        else:
            with st.chat_message("user"):
                st.markdown(msg["content"])

    if not st.session_state.state.alive:
        state = st.session_state.state
        st.markdown("---")
        st.subheader(t("in_memoriam", _lang()))

        if not state.biography:
            if st.button(t("generate_bio", _lang()), type="primary"):
                llm = _build_llm()
                with st.spinner(t("generating_bio", _lang())):
                    try:
                        bio_raw = llm.chat(
                            get_biography_system_prompt(state),
                            build_biography_prompt(state),
                        )
                        state.biography = bio_raw.strip()
                        st.rerun()
                    except Exception as e:
                        st.error(t("bio_failed", _lang(), error=str(e)))
        else:
            st.markdown(state.biography)
            st.download_button(
                t("download_bio", _lang()),
                data=state.biography,
                file_name=f"{state.name.replace(' ', '_')}_biography.txt",
                mime="text/plain",
            )

        st.info(t("died", _lang()))
    else:
        if prompt := st.chat_input(t("chat_placeholder", _lang())):
            state = st.session_state.state
            st.session_state.messages.append({"role": "player", "content": prompt})

            force_event = state.should_trigger_event()
            llm = _build_llm()
            with st.spinner("..."):
                try:
                    raw = llm.chat(
                        build_system_prompt(state),
                        build_turn_prompt(state, prompt, force_event=force_event),
                    )
                    narrative, delta = parse_response(raw)
                    was_alive = state.alive
                    state.apply_delta(delta, event_was_forced=force_event)
                except Exception as e:
                    st.error(t("llm_error", _lang(), error=str(e)))
                    st.stop()

                if was_alive and not state.alive:
                    try:
                        death_raw = llm.chat(
                            build_system_prompt(state),
                            f"The character has just died at age {state.age}. "
                            f"If the player narrated a timeskip to a later age, "
                            f"they did not survive to its end. "
                            f"Narrate the final moments in 2-4 sentences, in "
                            f"second person. Do not emit a JSON block.",
                        )
                        death_narrative, _ = parse_response(death_raw)
                        narrative = narrative + "\n\n" + death_narrative
                    except Exception:
                        pass

                    try:
                        bio_raw = llm.chat(
                            get_biography_system_prompt(state),
                            build_biography_prompt(state),
                        )
                        state.biography = bio_raw.strip()
                    except Exception:
                        state.biography = ""

                if state.alive:
                    _maybe_summarize_chronicle(state, llm)

            st.session_state.messages.append(
                {"role": "narrator", "content": narrative}
            )
            st.rerun()