"""Start point for the AI companion server (instead of main.py).

Starts only what the companion needs: the long polling route for the game and the MCP route for the AI.
Nothing of Mantella's speech-to-text, LLM or text-to-speech code is loaded.

Run from the repo root:  python companion_main.py

The settings (folder of the game, folder of Piper, voice from Piper or from an XTTS server, lip movement on or off)
are in companion.ini next to this file.
The server makes that file with its notes when it is missing (see src/companion/settings.py).
"""
import argparse
import asyncio
import os
import secrets

from fastapi import FastAPI
import uvicorn

from src.companion.command_queue import CompanionCommandQueue
from src.companion.companion_constants import companion_constants as consts
from src.companion.game_route import add_game_route
from src.companion.mcp_route import SERVER_VERSION, add_mcp_route
from src.companion.game_state import GAME_PROTOCOL
from src.companion.server_log import log, start_log_file
from src.companion.lips import LipSync
from src.companion.memory import MEMORY_FOLDER, CompanionMemory
from src.companion.mic_wake import MicWake
from src.companion.settings import SETTINGS_FILE, VOICE_XTTS, load_settings
from src.companion.voice import CompanionVoice
from src.companion.xtts import XttsVoice

TOKEN_FILE: str = "companion_token.txt"
DEFAULT_PORT: int = 4998 # Mantella itself uses 4999
DEFAULT_HOLD_SECONDS: float = 25.0


def load_or_create_token(token_file: str) -> str:
    """The token is the secret part of the MCP URL. It is created once and then reused, so the URL stays the same"""
    if os.path.isfile(token_file):
        with open(token_file, "r", encoding="utf-8") as file:
            token = file.read().strip()
        if token != "":
            return token
    token = secrets.token_urlsafe(24)
    with open(token_file, "w", encoding="utf-8") as file:
        file.write(token)
    return token


def create_app(token: str, hold_seconds: float = DEFAULT_HOLD_SECONDS, voice: CompanionVoice | None = None,
               mutes_game_lines: bool = False, game_folder: str = "",
               pause_wait_seconds: float = CompanionCommandQueue.PAUSE_WAIT_SECONDS, memory_folder: str = "") -> FastAPI:
    """
    Args:
        pause_wait_seconds: How long a command waits for a game that stands still (a menu) to go on
        game_folder: The folder of the game, for finding its animations by a word (find_gesture). Empty = not known
        voice: Makes the sound for the command say (see src/companion/voice.py). Without it the companion cannot speak
        mutes_game_lines: Whether the game mod is to cut off the sentences the game lets the companion say on its own
        memory_folder: The folder of the memory of the companion (see memory.py). Empty = no memory, no tool MEMORY
    """
    app = FastAPI()
    queue = CompanionCommandQueue(hold_seconds=hold_seconds, pause_wait_seconds=pause_wait_seconds)
    queue.mutes_game_lines = mutes_game_lines
    queue.game_folder = game_folder
    if memory_folder != "":
        queue.memory = CompanionMemory(memory_folder)
    add_game_route(app, queue)
    add_mcp_route(app, queue, token, voice)
    app.state.queue = queue
    return app


def add_mic_wake(app: FastAPI, level: float) -> MicWake:
    """Listens to the microphone while the server runs and ends the open WAIT_FOR_EVENT after every sentence of the
    player (see mic_wake.py). The microphone thread hands that over to the loop of the server"""
    queue: CompanionCommandQueue = app.state.queue
    loop_holder: dict[str, asyncio.AbstractEventLoop] = {}

    def on_speech_end(_seconds: float, _loudest: float) -> None:
        loop = loop_holder.get("loop")
        if loop is not None:
            asyncio.run_coroutine_threadsafe(queue.wake_for_player(), loop)

    mic = MicWake(on_speech_end, level)

    async def on_start() -> None:
        loop_holder["loop"] = asyncio.get_running_loop()

    app.add_event_handler("startup", on_start)
    app.add_event_handler("shutdown", mic.stop)
    return mic


def main():
    parser = argparse.ArgumentParser(description="AI companion server for Skyrim")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port for the game and the MCP route (default {DEFAULT_PORT})")
    parser.add_argument("--hold-seconds", type=float, default=DEFAULT_HOLD_SECONDS, help="How long a request of the game is held open while there is no command")
    parser.add_argument("--settings", default=SETTINGS_FILE, help="File with the settings (default: %(default)s). It is made if it is missing")
    parser.add_argument("--game-folder", default="", help="Folder of the game, for the voice of the companion. Counts instead of the one in the settings")
    parser.add_argument("--piper-folder", default="", help="Folder with piper.exe from the Mantella download. Counts instead of the one in the settings")
    args = parser.parse_args()

    token = load_or_create_token(TOKEN_FILE)
    settings, settings_source = load_settings(args.settings)
    game_folder = args.game_folder or settings.game_folder
    lips = LipSync(game_folder, settings.lipgen_folder, settings.facefx_folder, settings.fonix_file) if settings.lips else None
    xtts = (XttsVoice(settings.xtts_url, settings.xtts_voice, settings.xtts_language, settings.xtts_speed, settings.xtts_mood_voices)
            if settings.voice == VOICE_XTTS else None)
    xtts_start = xtts.start_server(settings.xtts_start) if xtts is not None and settings.xtts_start != "" else ""
    voice = CompanionVoice(game_folder, args.piper_folder or settings.piper_folder, lips=lips, xtts=xtts,
                           volume_percent=settings.voice_volume, talk_gestures=settings.talk_gestures, piper_voice=settings.piper_voice,
                           also_to=settings.voice_also_to)
    lip_files_change = voice.prepare_lip_files()
    app = create_app(token, args.hold_seconds, voice, settings.mute_game_lines, game_folder, memory_folder=MEMORY_FOLDER)
    log_file = start_log_file()
    mic_text = add_mic_wake(app, settings.mic_wake_level).start() if settings.mic_wake else 'off'
    log.info("SERVER started: version %s, protocol %d, port %d, a request of the game is held for %.0f s.", SERVER_VERSION, GAME_PROTOCOL, args.port, args.hold_seconds)

    print("")
    print("AI companion server")
    print(f"  Game route (this machine only): http://localhost:{args.port}{consts.ROUTE_GAME}")
    print(f"  MCP route:                      http://localhost:{args.port}{consts.ROUTE_MCP_PREFIX}{token}")
    print(f"  For the AI app, put the tunnel address in front: https://<tunnel-address>{consts.ROUTE_MCP_PREFIX}{token}")
    print(f"  Settings: {settings_source}")
    print(f"  Log file: {log_file}")
    print(f"  Memory of the companion: {os.path.abspath(MEMORY_FOLDER)}")
    if xtts_start != "":
        print(f"  XTTS server: {xtts_start}")
    print(f"  Voice of the companion (command say): {voice.describe_setup()}")
    if voice.describe_extra_roots() != "":
        print(f"  Voice of the companion, {voice.describe_extra_roots()}")
    print(f"  Game: {'Skyrim VR' if settings.vr else 'Skyrim Special Edition'} in {game_folder}")
    print(f"  Volume of the voice: {settings.voice_volume} %, hands move while talking: {'on' if settings.talk_gestures else 'off'}")
    print(f"  The game's own sentences of the companion: {'cut off' if settings.mute_game_lines else 'left as they are'}")
    print(f"  Lips of the companion: {voice.describe_lips()}")
    print(f"  Microphone ends the waiting of the AI when you have spoken: {mic_text}")
    if lip_files_change != "":
        print(f"  Lip files: {lip_files_change}")
    print("")

    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
