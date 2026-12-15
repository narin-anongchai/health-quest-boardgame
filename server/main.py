"""
FastAPI + WebSocket real-time server for Health Quest: What's the Matter?
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
import time
from pathlib import Path
from typing import Any, Dict, List

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .game_data import AVATARS, BOARD_TILES, VOCAB_REFERENCE
from .game_engine import GameManager, Room

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

manager = GameManager()
# room_code -> {player_id: WebSocket}
room_sockets: Dict[str, Dict[str, WebSocket]] = {}


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


async def broadcast_room(room: Room, events: List[Dict[str, Any]] | None = None) -> None:
    sockets = room_sockets.get(room.code, {})
    dead: List[str] = []
    for pid, ws in list(sockets.items()):
        try:
            payload = {
                "type": "state",
                "state": room.to_public_state(viewer_id=pid),
                "events": events or [],
            }
            await ws.send_json(payload)
        except Exception:
            dead.append(pid)
    for pid in dead:
        sockets.pop(pid, None)
        if pid in room.players:
            room.players[pid].connected = False


async def tick_loop() -> None:
    while True:
        await asyncio.sleep(1)
        try:
            for room in list(manager.rooms.values()):
                if room.phase not in ("lobby", "finished") and not room.paused:
                    events = room.tick()
                    await broadcast_room(room, events)
            manager.cleanup_stale_rooms()
        except Exception:
            pass


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(tick_loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Health Quest — Grade 9 English Board Game", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class CreateRoomRequest(BaseModel):
    name: str
    avatar_id: str | None = None
    duration_minutes: int = 30
    host_as_spectator: bool = False


class JoinRoomRequest(BaseModel):
    code: str
    name: str
    avatar_id: str | None = None
    token: str | None = None


@app.get("/")
async def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/meta")
async def get_meta():
    return {
        "avatars": AVATARS,
        "board_tiles": BOARD_TILES,
        "vocab_reference": VOCAB_REFERENCE,
        "lan_ip": get_lan_ip(),
    }


@app.post("/api/rooms")
async def create_room(req: CreateRoomRequest):
    try:
        room, player = manager.create_room(
            host_name=req.name,
            avatar_id=req.avatar_id,
            duration_minutes=req.duration_minutes,
            host_as_spectator=req.host_as_spectator,
        )
        return {
            "code": room.code,
            "player_id": player.id,
            "token": player.token,
            "state": room.to_public_state(viewer_id=player.id),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/rooms/join")
async def join_room(req: JoinRoomRequest):
    try:
        room, player = manager.join_room(
            code=req.code,
            name=req.name,
            avatar_id=req.avatar_id,
            token=req.token,
        )
        await broadcast_room(room, [{"type": "sound", "sound": "join"}])
        return {
            "code": room.code,
            "player_id": player.id,
            "token": player.token,
            "state": room.to_public_state(viewer_id=player.id),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.websocket("/ws/{code}/{player_id}")
async def websocket_endpoint(websocket: WebSocket, code: str, player_id: str, token: str = ""):
    clean_code = code.strip().upper()
    room = manager.rooms.get(clean_code)
    if not room or player_id not in room.players or room.players[player_id].token != token:
        await websocket.close(code=4001)
        return

    await websocket.accept()
    room_sockets.setdefault(clean_code, {})[player_id] = websocket
    room.players[player_id].connected = True
    room.last_activity = time.time()

    await broadcast_room(room)

    try:
        while True:
            data = await websocket.receive_json()
            room.last_activity = time.time()
            action = data.get("action")
            if action == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            events: List[Dict[str, Any]] = []

            if action == "start_game" and player_id == room.host_id:
                try:
                    events = room.start_game()
                except ValueError as err:
                    await websocket.send_json({"type": "error", "message": str(err)})
                    continue

            elif action == "update_settings" and player_id == room.host_id and room.phase == "lobby":
                mins = max(1, min(60, int(data.get("duration_minutes", 30))))
                room.duration_seconds = mins * 60
                room.remaining_seconds = mins * 60
                room.add_log(f"⏱️ เปลี่ยนเวลาแข่งขันเป็น {mins} นาที", "system")

            elif action == "change_avatar" and room.phase == "lobby":
                req_avatar = data.get("avatar_id")
                p = room.players[player_id]
                if not p.is_spectator and req_avatar:
                    p.avatar_id = room.pick_avatar(req_avatar)

            elif action == "roll_dice":
                events = room.handle_roll_dice(player_id)

            elif action == "quarantine_choice":
                events = room.handle_quarantine_choice(player_id, str(data.get("choice", "skip")))

            elif action == "submit_answer":
                events = room.handle_submit_answer(player_id, str(data.get("answer", "")))

            elif action == "choose_target":
                events = room.handle_pharmacy_target(player_id, str(data.get("target_id", "")))

            elif action == "continue_feedback":
                events = room.continue_from_feedback(player_id)

            elif action == "toggle_pause" and player_id == room.host_id:
                if room.phase not in ("lobby", "finished"):
                    room.paused = not room.paused
                    room.add_log("⏸️ พักเกมชั่วคราว" if room.paused else "▶️ เล่นเกมต่อ!", "system")

            elif action == "end_game" and player_id == room.host_id:
                if room.phase not in ("lobby", "finished"):
                    events = room.finish_game("ผู้ดูแลห้องจบเกม")

            elif action == "play_again" and player_id == room.host_id:
                room.phase = "lobby"
                room.remaining_seconds = room.duration_seconds
                room.fever_time = False
                room.paused = False
                room.add_log("🔄 กลับสู่ห้องรอเพื่อเริ่มรอบใหม่!", "system")

            elif action == "reaction":
                emoji = str(data.get("emoji", "👏"))[:4]
                sender = room.players[player_id]
                events = [{"type": "reaction", "player_name": sender.name, "emoji": emoji}]

            elif action == "kick_player" and player_id == room.host_id and room.phase == "lobby":
                kick_id = data.get("target_id")
                if kick_id and kick_id != room.host_id and kick_id in room.players:
                    kicked = room.players.pop(kick_id)
                    if kick_id in room.turn_order:
                        room.turn_order.remove(kick_id)
                    ws_kick = room_sockets.get(clean_code, {}).pop(kick_id, None)
                    if ws_kick:
                        with contextlib.suppress(Exception):
                            await ws_kick.close(code=4002)
                    room.add_log(f"🚪 นำ {kicked.name} ออกจากห้องรอ", "system")

            await broadcast_room(room, events)

    except WebSocketDisconnect:
        pass
    finally:
        if room_sockets.get(clean_code, {}).get(player_id) is websocket:
            room_sockets[clean_code].pop(player_id, None)
        if player_id in room.players:
            room.players[player_id].connected = False
            await broadcast_room(room)
