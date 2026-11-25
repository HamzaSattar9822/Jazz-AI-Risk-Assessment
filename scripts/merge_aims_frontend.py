#!/usr/bin/env python3
"""Merge SYRA auth + progressive create into the AIMS UI copy, then publish as frontend."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AIMS_SRC = ROOT / "AIMS — JazzWorld AI Management System (2) copy.html"
SYRA_SRC = ROOT / "SYRA_Frontend.html"
OUT_AIMS = AIMS_SRC
OUT_FRONTEND = SYRA_SRC


def brace_end(text: str, start: int) -> int:
    depth = 0
    for k, ch in enumerate(text[start:], start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return k + 1
    raise RuntimeError("unbalanced braces")


def extract_function(text: str, marker: str) -> str:
    i = text.index(marker)
    line_start = text.rfind("\n", 0, i) + 1
    start_brace = text.index("{", i)
    return text[line_start : brace_end(text, start_brace)]


def main() -> None:
    syra = SYRA_SRC.read_text(encoding="utf-8")
    aims = AIMS_SRC.read_text(encoding="utf-8")

    # Strip Claude artifact wrapper if present.
    real = aims.find("<!doctype html>\n<html lang")
    if real > 0:
        aims = aims[real:]
        # Drop trailing wrapper debris after final </html>
        end = aims.rfind("</html>")
        if end >= 0:
            aims = aims[: end + len("</html>")] + "\n"

    # --- CSS from SYRA ---
    session_css_start = syra.index("      .session-status {")
    session_css_end = syra.index("      body[data-theme=\"light\"] .session-status")
    # include light-theme session rules through the next blank rule block end
    light = syra.index("body[data-theme=\"light\"] .session-status")
    # take until next CSS rule that isn't session-related (heuristic: next "\n      ." after light block)
    light_chunk = syra[light:]
    cut = light_chunk.find("\n      .tb-right")
    if cut < 0:
        cut = light_chunk.find("\n      .eng-pill")
    if cut < 0:
        cut = 450
    session_css = syra[session_css_start : light + cut]

    auth_css_start = syra.index("/* Auth gate: require sign-in before using the portal */")
    auth_css_end = syra.index("</style>", auth_css_start)
    auth_css = syra[auth_css_start:auth_css_end].rstrip() + "\n"

    if "/* Auth gate:" not in aims:
        aims = aims.replace("</style>", "\n" + session_css + "\n" + auth_css + "</style>", 1)

    # --- Auth gate HTML ---
    gate_start = syra.index('<div id="authGate"')
    gate_end = syra.index('<div id="app">', gate_start)
    gate_html = syra[gate_start:gate_end]
    if 'id="authGate"' not in aims:
        aims = aims.replace(
            '<body data-theme="light">\n    <div id="app">',
            '<body data-theme="light" class="auth-required">\n    '
            + gate_html
            + '<div id="app">',
            1,
        )
    else:
        aims = aims.replace(
            '<body data-theme="light">',
            '<body data-theme="light" class="auth-required">',
            1,
        )

    # --- Topbar session chrome ---
    sess_start = syra.index('<div\n              class="session-status"')
    if sess_start < 0 or "session-status" not in syra[sess_start : sess_start + 40]:
        sess_start = syra.index('class="session-status"')
        sess_start = syra.rfind("<div", 0, sess_start)
    sso_id = syra.index('id="ssoBtn"')
    sess_end = syra.index("</button>", sso_id) + len("</button>")
    session_html = syra[sess_start:sess_end]

    if 'id="sessionStatus"' not in aims:
        marker = '          <div class="tb-right">\n            <span class="eng-pill"'
        if marker not in aims:
            marker = '          <div class="tb-right">'
            insert_at = aims.index(marker) + len(marker)
            aims = aims[:insert_at] + "\n            " + session_html + aims[insert_at:]
        else:
            aims = aims.replace(
                marker,
                '          <div class="tb-right">\n            '
                + session_html
                + '\n            <span class="eng-pill"',
                1,
            )

    # --- CFG: no silent demo auto-login ---
    aims = aims.replace(
        '            email: "ayesha.khan@jazz.example",\n            password: "JazzDemo-2026",',
        '            email: "",\n            password: "",',
        1,
    )

    # --- PROFILE ---
    old_profile = '        const PROFILE = { name: "Ayesha Khan", unit: "Technology" };'
    new_profile = """        const PROFILE = {
          name: "",
          unit: "",
          email: "",
          role: "",
          roles: [],
          signedIn: false,
        };"""
    if old_profile in aims:
        aims = aims.replace(old_profile, new_profile, 1)

    # --- Replace auth stack (ACCESS_TOKEN ... apiFetch) ---
    aims_auth_start = aims.index('        let ACCESS_TOKEN = "";')
    aims_auth_end = aims.index(
        "        /** Map server session slots into the live left-hand form. */",
        aims_auth_start,
    )
    syra_auth_start = syra.index('        let ACCESS_TOKEN = "";')
    syra_auth_end = syra.index(
        "        /** Map server session slots into the live left-hand form. */",
        syra_auth_start,
    )
    aims = aims[:aims_auth_start] + syra[syra_auth_start:syra_auth_end] + aims[aims_auth_end:]

    # --- Progressive create helpers + openServerSession ---
    helpers = (
        extract_function(syra, "function ensureFormPanelVisible")
        + "\n        "
        + extract_function(syra, "function showProgressStatus")
        + "\n        "
        + extract_function(syra, "async function openServerSession")
        + "\n"
    )
    aims_open_start = aims.index("        async function openServerSession")
    aims_open_brace = aims.index("{", aims_open_start)
    aims_open_end = brace_end(aims, aims_open_brace)
    # replace only openServerSession; insert helpers just before it
    aims = aims[:aims_open_start] + helpers + aims[aims_open_end:]

    # --- Boot auth gate form + session restore ---
    wire = extract_function(syra, "(function wireAuthGateForm()")
    # IIFE needs closing )();
    wire_i = syra.index("(function wireAuthGateForm()")
    wire_full = syra[wire_i : syra.index(")();", wire_i) + 4]
    boot_i = syra.index("(async function bootAuth()")
    boot_full = syra[boot_i : syra.index(")();", boot_i) + 4]

    if "wireAuthGateForm" not in aims:
        # Insert before the last </script> in the document
        script_close = aims.rfind("</script>")
        aims = (
            aims[:script_close]
            + "\n        "
            + wire_full
            + "\n        "
            + boot_full
            + "\n      "
            + aims[script_close:]
        )

    OUT_AIMS.write_text(aims, encoding="utf-8")
    OUT_FRONTEND.write_text(aims, encoding="utf-8")
    print(f"Wrote {OUT_AIMS.name} ({OUT_AIMS.stat().st_size} bytes)")
    print(f"Wrote {OUT_FRONTEND.name} ({OUT_FRONTEND.stat().st_size} bytes)")
    for needle in [
        "authGate",
        "sessions/stream",
        "bootAuth",
        "passwordSignIn",
        "sessionStatus",
        "auth-required",
    ]:
        print(f"  {needle}: {aims.count(needle)}")


if __name__ == "__main__":
    main()
