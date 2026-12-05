"""Dashboard API for Sniper Bot. Runs inside the bot process on Railway.

Loaded from bot.py before bot.run(). Reads the running bot through sys.modules["__main__"].
Environment variables:
  DISCORD_CLIENT_ID      the bot's application id
  DISCORD_CLIENT_SECRET  from the Discord developer portal (keep secret)
  API_PUBLIC_URL         https://api.sniper.arqen.site
  SITE_URL               https://sniper.arqen.site
  DATA_FILE              /data/vouches.json (transcripts are saved beside it)
  PORT                   set by Railway
"""
import json
import os
import secrets
import sys
import time
import traceback
from datetime import datetime, timezone
from urllib.parse import urlencode

import aiohttp
from aiohttp import web

M = sys.modules["__main__"]
bot = M.bot
db, save = M.db, M.save

CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "1571238975090335884")
CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "")
API_URL = os.getenv("API_PUBLIC_URL", "https://api.snipe.wisp.uno").rstrip("/")
SITE_URL = os.getenv("SITE_URL", "https://snipe.wisp.uno").rstrip("/")
REDIRECT = API_URL + "/api/auth/callback"
PORT = int(os.getenv("PORT", "8080"))
DATA_DIR = os.path.dirname(os.getenv("DATA_FILE", "vouches.json")) or "."
TRANSCRIPT_DIR = os.path.join(DATA_DIR, "transcripts")

API = "https://discord.com/api/v10"
COOKIE = "sniper_session"
SESSION_SECONDS = 7 * 24 * 3600
GUILD_REFRESH_SECONDS = 300
MANAGE_GUILD, ADMINISTRATOR = 0x20, 0x08
LOG_CAP = 1000
TICKET_HISTORY_CAP = 500

SESSIONS = {}   # session id -> {token, user, name, avatar, guilds, fetched, expires}
STATES = {}     # oauth state -> time created
_runner = None
_started = False
routes = web.RouteTableDef()


# ---------- helpers ----------

def iso_now():
    return datetime.now(timezone.utc).isoformat()


def iso_from_ts(ts):
    return datetime.fromtimestamp(float(ts), timezone.utc).isoformat()


def add_url(guild_id):
    """Discord's add-bot link with this server already picked."""
    return "https://discord.com/oauth2/authorize?" + urlencode({
        "client_id": CLIENT_ID, "permissions": 8, "integration_type": 0,
        "scope": "bot applications.commands", "guild_id": guild_id,
        "disable_guild_select": "true"})


def who(guild, uid):
    if not uid:
        return "-"
    member = guild.get_member(int(uid))
    return str(member) if member else f"ID {uid}"


def in_guild(channel_id, guild_id):
    if not channel_id:
        return False
    ch = bot.get_channel(int(channel_id))
    return ch is not None and ch.guild is not None and ch.guild.id == guild_id


def limit_of(request, default=100):
    try:
        return max(1, min(500, int(request.query.get("limit", default))))
    except ValueError:
        return default


def uptime_text():
    s = int(time.time() - M.BOT_STARTED)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    return f"{d}d {h}h {s // 60}m"


def current_session(request):
    sid = request.cookies.get(COOKIE)
    s = SESSIONS.get(sid) if sid else None
    if s is None or s["expires"] < time.time():
        SESSIONS.pop(sid, None)
        raise web.HTTPUnauthorized()
    return s


async def fetch_guilds(token):
    """Servers where the person can manage the bot: owner, Manage Server or Administrator."""
    async with aiohttp.ClientSession() as http:
        async with http.get(f"{API}/users/@me/guilds",
                            headers={"Authorization": f"Bearer {token}"}) as r:
            if r.status != 200:
                raise web.HTTPUnauthorized()
            raw = await r.json()
    out = {}
    for g in raw:
        perms = int(g.get("permissions", 0))
        if g.get("owner") or perms & (MANAGE_GUILD | ADMINISTRATOR):
            out[str(g["id"])] = {"id": str(g["id"]), "name": g["name"], "icon": g.get("icon")}
    return out


async def guilds_for(s):
    if time.time() - s["fetched"] > GUILD_REFRESH_SECONDS:
        s["guilds"] = await fetch_guilds(s["token"])
        s["fetched"] = time.time()
    return s["guilds"]


async def guild_access(request):
    """The server in the URL, if the person can manage it and the bot is in it."""
    s = current_session(request)
    gid = request.match_info["gid"]
    if not gid.isdigit():
        raise web.HTTPBadRequest()
    if gid not in await guilds_for(s):
        raise web.HTTPForbidden(text="You need Manage Server in this server.")
    guild = bot.get_guild(int(gid))
    if guild is None:
        raise web.HTTPNotFound(text="The bot isn't in this server.")
    return guild


# ---------- login ----------

@routes.get("/api/auth/login")
async def login(request):
    state = secrets.token_urlsafe(16)
    STATES[state] = time.time()
    url = "https://discord.com/oauth2/authorize?" + urlencode({
        "client_id": CLIENT_ID, "redirect_uri": REDIRECT, "response_type": "code",
        "scope": "identify guilds", "state": state})
    raise web.HTTPFound(url)


@routes.get("/api/auth/callback")
async def callback(request):
    code = request.query.get("code")
    state = request.query.get("state")
    if not code or state not in STATES or time.time() - STATES.pop(state) > 600:
        raise web.HTTPBadRequest(text="Login expired. Try again.")
    async with aiohttp.ClientSession() as http:
        async with http.post(f"{API}/oauth2/token", data={
                "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
                "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT}) as r:
            if r.status != 200:
                raise web.HTTPBadRequest(text="Discord refused the login. Try again.")
            tok = await r.json()
        async with http.get(f"{API}/users/@me",
                            headers={"Authorization": f"Bearer {tok['access_token']}"}) as r:
            me = await r.json()
    guilds = await fetch_guilds(tok["access_token"])
    sid = secrets.token_urlsafe(32)
    SESSIONS[sid] = {
        "token": tok["access_token"], "user": str(me["id"]),
        "name": me.get("global_name") or me["username"], "avatar": me.get("avatar"),
        "guilds": guilds, "fetched": time.time(), "expires": time.time() + SESSION_SECONDS}
    resp = web.HTTPFound(SITE_URL + "/dashboard/")
    resp.set_cookie(COOKIE, sid, max_age=SESSION_SECONDS, path="/",
                    httponly=True, secure=True, samesite="Lax")
    raise resp


@routes.get("/api/auth/logout")
async def logout(request):
    SESSIONS.pop(request.cookies.get(COOKIE), None)
    resp = web.HTTPFound(SITE_URL + "/")
    resp.set_cookie(COOKIE, "", max_age=0, path="/", httponly=True, secure=True, samesite="Lax")
    raise resp


@routes.get("/api/me")
async def me(request):
    s = current_session(request)
    return web.json_response({"id": s["user"], "name": s["name"], "avatar": s["avatar"]})


@routes.get("/api/me/guilds")
async def my_guilds(request):
    s = current_session(request)
    items = []
    for g in (await guilds_for(s)).values():
        items.append({"id": g["id"], "name": g["name"], "icon": g["icon"],
                      "bot": bot.get_guild(int(g["id"])) is not None,
                      "add_url": add_url(g["id"])})
    items.sort(key=lambda g: (not g["bot"], g["name"].lower()))
    return web.json_response(items)


@routes.get("/api/stats")
async def stats(request):
    d = db()
    return web.json_response({
        "servers": len(bot.guilds),
        "users": sum(g.member_count or 0 for g in bot.guilds),
        "commands": d.get("dash_stats", {}).get("commands", 0),
        "uptime": uptime_text(),
    })


# ---------- data for the dashboard ----------

@routes.get("/api/guilds/{gid}/logs")
async def logs(request):
    guild = await guild_access(request)
    rows = list(reversed(db().get("dash_logs", {}).get(str(guild.id), [])))
    return web.json_response({"items": rows[:limit_of(request)]})


@routes.get("/api/guilds/{gid}/tickets")
async def tickets(request):
    guild = await guild_access(request)
    data = db()
    rows = []
    for cid, t in data.get("tickets", {}).items():
        if in_guild(cid, guild.id):
            ch = bot.get_channel(int(cid))
            rows.append({"id": cid, "time": ch.created_at.isoformat(), "ticket": ch.name,
                         "status": "Open", "claimed_by": who(guild, t.get("claimed_by"))
                         if t.get("claimed_by") else "Unclaimed"})
    rows += data.get("dash_tickets", {}).get(str(guild.id), [])
    rows.sort(key=lambda r: r["time"], reverse=True)
    return web.json_response({"items": rows[:limit_of(request)]})


@routes.get("/api/guilds/{gid}/transcripts")
async def transcripts(request):
    guild = await guild_access(request)
    rows = [t for t in db().get("dash_tickets", {}).get(str(guild.id), []) if t.get("transcript")]
    return web.json_response({"items": rows[:limit_of(request)]})


@routes.get("/api/guilds/{gid}/transcripts/{tid}")
async def transcript(request):
    guild = await guild_access(request)
    tid = request.match_info["tid"]
    if not tid.isdigit():
        raise web.HTTPBadRequest()
    known = any(t["id"] == tid and t.get("transcript")
                for t in db().get("dash_tickets", {}).get(str(guild.id), []))
    path = os.path.join(TRANSCRIPT_DIR, str(guild.id), f"{tid}.json")
    if not known or not os.path.exists(path):
        raise web.HTTPNotFound(text="No transcript found.")
    with open(path) as f:
        return web.json_response(json.load(f))


@routes.get("/api/guilds/{gid}/modcases")
async def modcases(request):
    guild = await guild_access(request)
    data = db()
    rows = []
    for i, e in enumerate(data.get("modlog", [])):
        if e.get("guild") == guild.id:
            rows.append({"id": f"m{i}", "time": iso_from_ts(e["time"]),
                         "case": f"#{e['case']}" if e.get("case") else "-",
                         "action": e["action"], "user": who(guild, e["target"]),
                         "reason": e.get("reason", "")})
    for uid, items in data.get("warnings", {}).items():
        for w in items:
            if w.get("guild") == guild.id:
                rows.append({"id": f"w{w['case']}", "time": iso_from_ts(w["time"]),
                             "case": f"#{w['case']}", "action": "Warn",
                             "user": who(guild, uid), "reason": w.get("reason", "")})
    rows.sort(key=lambda r: r["time"], reverse=True)
    return web.json_response({"items": rows[:limit_of(request)]})


@routes.get("/api/guilds/{gid}/giveaways")
async def giveaways(request):
    guild = await guild_access(request)
    rows = []
    for mid, g in db().get("giveaways", {}).items():
        if in_guild(g.get("channel"), guild.id):
            status = "Cancelled" if g["cancelled"] else "Ended" if g["ended"] else "Active"
            rows.append({"id": mid, "time": iso_from_ts(g["ends"]), "title": g["prize"],
                         "status": status, "entries": len(set(g["entries"]))})
    rows.sort(key=lambda r: r["time"], reverse=True)
    return web.json_response({"items": rows[:limit_of(request)]})


# ---------- recording logs, tickets, transcripts and commands ----------

def record_log(guild, category, title, fields):
    data = db()
    cfg = M.logs_cfg(data)
    if not cfg["on"].get(category) or not cfg["channels"].get(category):
        return
    user = next((str(v) for n, v in fields if n in ("Member", "User", "Author", "Created by")), "-")
    details = ", ".join(f"{n}: {v}" for n, v in fields if n not in ("Member", "User", "Author"))
    text = title + (f" · {details}" if details else "")
    store = data.setdefault("dash_logs", {}).setdefault(str(guild.id), [])
    store.append({"id": secrets.token_hex(6), "time": iso_now(),
                  "category": M.LOG_CATEGORIES[category][0], "user": user, "details": text[:500]})
    del store[:-LOG_CAP]
    save(data)


_orig_log_event = M.log_event


async def log_event_recorded(guild, category, title, fields=None):
    try:
        record_log(guild, category, title, fields or [])
    except Exception as e:
        print(f"Dashboard log failed: {e}")
    await _orig_log_event(guild, category, title, fields)


def remember_ticket(guild, channel, t, closer, reason, has_transcript):
    data = db()
    store = data.setdefault("dash_tickets", {}).setdefault(str(guild.id), [])
    store.insert(0, {"id": str(channel.id), "time": iso_now(), "ticket": channel.name,
                     "status": "Closed", "claimed_by": who(guild, t.get("claimed_by")),
                     "opened_by": who(guild, t["owner"]), "closed_by": who(guild, closer.id),
                     "reason": reason, "transcript": has_transcript})
    del store[TICKET_HISTORY_CAP:]
    save(data)


async def save_transcript(channel, closer, reason):
    messages = []
    async for m in channel.history(limit=500, oldest_first=True):
        messages.append({"author": str(m.author), "time": m.created_at.isoformat(),
                         "content": m.content or ("[attachment]" if m.attachments else "")})
    folder = os.path.join(TRANSCRIPT_DIR, str(channel.guild.id))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{channel.id}.json")
    with open(path + ".tmp", "w") as f:
        json.dump({"title": channel.name, "messages": messages}, f)
    os.replace(path + ".tmp", path)
    return True


_orig_close_ticket = M.close_ticket


async def close_ticket_recorded(channel, closer, reason):
    t = db().get("tickets", {}).get(str(channel.id))
    if t is not None and channel.guild is not None:
        saved = False
        try:
            saved = await save_transcript(channel, closer, reason)
        except Exception as e:
            print(f"Transcript save failed: {e}")
            traceback.print_exc()
        remember_ticket(channel.guild, channel, t, closer, reason, saved)
    return await _orig_close_ticket(channel, closer, reason)


def count_command():
    data = db()
    stats_ = data.setdefault("dash_stats", {})
    stats_["commands"] = stats_.get("commands", 0) + 1
    save(data)


@bot.listen("on_command")
async def count_prefix_command(ctx):
    count_command()


@bot.listen("on_app_command_completion")
async def count_slash_command(interaction, command):
    count_command()


# Replace the functions the rest of bot.py calls by name. They look these up at call time.
M.log_event = log_event_recorded
M.close_ticket = close_ticket_recorded


# ---------- web server ----------

@web.middleware
async def api_middleware(request, handler):
    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        try:
            resp = await handler(request)
        except web.HTTPException as e:
            resp = e
        except Exception:
            traceback.print_exc()
            resp = web.json_response({"error": "Something went wrong."}, status=500)
    resp.headers["Access-Control-Allow-Origin"] = SITE_URL
    resp.headers["Access-Control-Allow-Credentials"] = "true"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


@bot.listen("on_ready")
async def start_api():
    global _started, _runner
    if _started:
        return
    _started = True
    app = web.Application(middlewares=[api_middleware])
    app.add_routes(routes)
    _runner = web.AppRunner(app)
    await _runner.setup()
    await web.TCPSite(_runner, "0.0.0.0", PORT).start()
    print(f"Dashboard API listening on port {PORT}")


# ---------- hooks that replace the bot.py edits ----------
# bot.py is not changed. These run when the dashboard loads, right before the bot connects.

from datetime import timedelta  # noqa: E402


def _save_atomic(data):
    """Same job as bot.py's save(), but writes to a temp file first so a crash can't corrupt the data."""
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=60)).isoformat()
    data["msg_daily"] = {d: v for d, v in data["msg_daily"].items() if d >= cutoff}
    real = os.getenv("DATA_FILE", "vouches.json")
    tmp = real + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, real)
    M._db_cache["data"] = None
    M._sync_apps_panel(data)


save = _save_atomic
M.save = _save_atomic


_orig_log_mod = M.log_mod


async def log_mod_with_guild(ctx, action, target_id, reason, case=None):
    """Runs bot.py's log_mod, then records which server the action happened in."""
    await _orig_log_mod(ctx, action, target_id, reason, case)
    data = db()
    if data.get("modlog"):
        data["modlog"][-1]["guild"] = ctx.guild.id
        save(data)


M.log_mod = log_mod_with_guild


_orig_warn_callback = M.warn_add.callback


async def warn_with_guild(ctx, member, reason, dm=False):
    """Runs the warn command, then records which server the warning was given in."""
    await _orig_warn_callback(ctx, member, reason, dm)
    data = db()
    items = data["warnings"].get(str(member.id), [])
    if items:
        items[-1]["guild"] = ctx.guild.id
        save(data)


M.warn_add.callback = warn_with_guild
