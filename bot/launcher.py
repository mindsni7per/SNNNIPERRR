"""Starts Sniper Bot with the dashboard. bot.py is NOT edited.

Railway start command:  python launcher.py

1. Makes vouches.json in the project folder a link to DATA_FILE (on the Railway volume).
2. Runs bot.py exactly as if you ran it directly.
3. Loads the dashboard (dashboard_web.py) right before the bot connects to Discord.
"""
import os
import runpy
import shutil

import discord.ext.commands as commands_mod

REAL = os.getenv("DATA_FILE", "vouches.json")
os.makedirs(os.path.dirname(os.path.abspath(REAL)), exist_ok=True)

if REAL != "vouches.json":
    if (os.path.exists("vouches.json") and not os.path.islink("vouches.json")
            and not os.path.exists(REAL)):
        shutil.copy("vouches.json", REAL)
    if os.path.lexists("vouches.json"):
        os.remove("vouches.json")
    os.symlink(os.path.abspath(REAL), "vouches.json")

_original_run = commands_mod.Bot.run


def _run_with_dashboard(self, token, *args, **kwargs):
    import dashboard_web  # noqa: F401  (adds the web API and the data hooks)
    return _original_run(self, token, *args, **kwargs)


commands_mod.Bot.run = _run_with_dashboard

runpy.run_path("bot.py", run_name="__main__")
