"""The settings of the companion server. They are kept in a file next to the server (companion.ini),
so that nobody has to type them when starting it.

The file is made with its notes the first time the server starts. A value that is left empty stands for
what the server would take on its own. What is given when starting the server (eg --game-folder) counts first.
"""
import configparser
import os
from dataclasses import dataclass, field

from src.companion.mic_wake import DEFAULT_LEVEL as DEFAULT_MIC_WAKE_LEVEL, HIGHEST_LEVEL as HIGHEST_MIC_WAKE_LEVEL, LOWEST_LEVEL as LOWEST_MIC_WAKE_LEVEL
from src.companion.voice import DEFAULT_GAME_FOLDER, DEFAULT_PIPER_FOLDER
from src.companion.xtts import DEFAULT_XTTS_LANGUAGE, DEFAULT_XTTS_SPEED, DEFAULT_XTTS_URL, DEFAULT_XTTS_VOICE, HIGHEST_XTTS_SPEED, LOWEST_XTTS_SPEED

SETTINGS_FILE: str = "companion.ini"
SECTION: str = "companion"
KEY_GAME_FOLDER: str = "game_folder"
KEY_VR: str = "vr"
KEY_MOD_ORGANIZER: str = "mod_organizer"
KEY_MOD_ORGANIZER_SE: str = "mod_organizer_se"
KEY_GAME_FOLDER_SE: str = "game_folder_se"
# Further folders that get the voice too (see the note in DEFAULT_TEXT)
KEY_VOICE_ALSO_TO: str = "voice_also_to"
DEFAULT_GAME_FOLDER_SE: str = r"F:\SteamLibrary\steamapps\common\Skyrim Special Edition"
OFF_WORDS: list[str] = ["off", "no", "false", "0"]
KEY_PIPER_FOLDER: str = "piper_folder"
KEY_VOICE: str = "voice"
KEY_PIPER_VOICE: str = "piper_voice"
KEY_XTTS_URL: str = "xtts_url"
KEY_XTTS_VOICE: str = "xtts_voice"
KEY_XTTS_MOOD_VOICES: str = "xtts_mood_voices"
KEY_XTTS_SPEED: str = "xtts_speed"
KEY_XTTS_LANGUAGE: str = "xtts_language"
KEY_XTTS_START: str = "xtts_start"
KEY_VOICE_VOLUME: str = "voice_volume"
KEY_TALK_GESTURES: str = "talk_gestures"
KEY_MUTE_GAME_LINES: str = "mute_game_lines"
DEFAULT_VOICE_VOLUME: int = 100
LOWEST_VOICE_VOLUME: int = 10
HIGHEST_VOICE_VOLUME: int = 400
VOICE_PIPER: str = "piper"
VOICE_XTTS: str = "xtts"
KEY_LIPS: str = "lips"
KEY_LIPGEN_FOLDER: str = "lipgen_folder"
KEY_FACEFX_FOLDER: str = "facefx_folder"
KEY_FONIX_FILE: str = "fonix_file"
# The microphone ends the open WAIT_FOR_EVENT when the player has spoken (see mic_wake.py)
KEY_MIC_WAKE: str = "mic_wake"
KEY_MIC_WAKE_LEVEL: str = "mic_wake_level"
ON_WORDS: list[str] = ["on", "yes", "true", "1"]

DEFAULT_TEXT: str = f"""; Settings of the AI companion server. The server reads them when it starts.
; A value that is left empty stands for what is written in the note above it.

[{SECTION}]

; Which game the companion plays in. The server and build.py of the game mod both go by this.
; on = Skyrim VR, in the folder {KEY_GAME_FOLDER}
; off = Skyrim Special Edition (without VR), in the folder {KEY_GAME_FOLDER_SE}
; After changing this: run build.py --install of the game mod and start the server anew.
{KEY_VR} = on

; The folder of Skyrim VR.
; Empty: {DEFAULT_GAME_FOLDER}
{KEY_GAME_FOLDER} =

; The folder of Skyrim Special Edition.
; Empty: {DEFAULT_GAME_FOLDER_SE}
{KEY_GAME_FOLDER_SE} =

; Further folders the voice of the companion is put into as well, so that it speaks in a second installation of the
; game too (eg a modlist like Nolvus with its own copy of the game). Each is a folder that holds Sound\\Voice\\KI_MCP_Gefaehrte.esp:
; the Data folder of that game, or the folder of the game mod in its Mod Organizer. Several with ; between them.
; Empty: only the game folder above
{KEY_VOICE_ALSO_TO} =

; Mod Organizer for Skyrim VR and the one for Skyrim Special Edition: the file ModOrganizer.exe with its folder.
; companion_start starts the one of the game that 'vr' names, if it is not running yet.
; Empty: Mod Organizer is not started
{KEY_MOD_ORGANIZER} =
{KEY_MOD_ORGANIZER_SE} =

; The folder with piper.exe from the Mantella download, which makes the voice.
; Empty: the folder "piper" next to the server
{KEY_PIPER_FOLDER} =

; What makes the voice of the companion:
; {VOICE_PIPER} = Piper, with the voice the character has in the game. Quick, but it only pronounces English.
; {VOICE_XTTS} = an XTTS server that runs next to this one (start it first). It speaks other languages too, German among them,
;        and takes a few seconds for every sentence. If it does not answer, Piper speaks instead.
; After changing this, start the server anew and connect the AI anew: it is told which language to write in.
; Empty: {VOICE_PIPER}
{KEY_VOICE} =

; Only when Piper speaks: a voice model of your own instead of the voice the character has in the game, eg a German one.
; Its name (the files <name>.onnx and <name>.onnx.json in the folder "models" of the Piper folder), or the .onnx file
; with its folder. The AI is told to write in the language the model names in its .onnx.json.
; Voices: https://huggingface.co/rhasspy/piper-voices (eg de/de_DE/eva_k/x_low)
; Empty: the voice of the character (English)
{KEY_PIPER_VOICE} =

; Only for {KEY_VOICE} = {VOICE_XTTS}: where the XTTS server listens.
; Empty: {DEFAULT_XTTS_URL}
{KEY_XTTS_URL} =

; Only for {KEY_VOICE} = {VOICE_XTTS}: the voice, one the XTTS server knows (one of those built in, or the name of a recording
; in its folder of voices).
; Empty: {DEFAULT_XTTS_VOICE}
{KEY_XTTS_VOICE} =

; Only for {KEY_VOICE} = {VOICE_XTTS}: a voice of its own for a mood of the command mood (confident, playful, annoyed,
; exhausted, cold, pleased), eg one made from glad recordings for pleased. Written as mood: voice, with commas between them,
; eg pleased: aela_froh, annoyed: aela_genervt. The voice has to be one the XTTS server knows.
; Empty, and for every mood that is not named: the voice above
{KEY_XTTS_MOOD_VOICES} =

; Only for {KEY_VOICE} = {VOICE_XTTS}: how fast the voice speaks. 1.0 = as the voice speaks on its own, 1.2 = a fifth faster
; ({LOWEST_XTTS_SPEED} to {HIGHEST_XTTS_SPEED}). The XTTS server gets it as "speed".
; Empty: {DEFAULT_XTTS_SPEED}
{KEY_XTTS_SPEED} =

; Only for {KEY_VOICE} = {VOICE_XTTS}: the language the companion speaks, as XTTS names it (de, en, fr ...).
; Empty: {DEFAULT_XTTS_LANGUAGE}
{KEY_XTTS_LANGUAGE} =

; Only for {KEY_VOICE} = {VOICE_XTTS}: the file that starts the XTTS server (eg D:\\xtts\\start-xtts-server.bat). If the XTTS server
; is not running when this server starts, this server starts it in a window of its own and waits until it is ready.
; Empty: the XTTS server is not started, start it yourself
{KEY_XTTS_START} =

; How loud the voice of the companion is put into the game, in percent: 100 = as the voice makes it, 200 = twice as loud
; ({LOWEST_VOICE_VOLUME} to {HIGHEST_VOICE_VOLUME}). Above 100 the loud parts are pressed together, so that nothing crackles.
; A sentence the companion calls out (say with loud) is louder still.
; Empty: {DEFAULT_VOICE_VOLUME}
{KEY_VOICE_VOLUME} =

; on = the companion moves its hands while it talks, as long as it stands around.
; off = it keeps still.
{KEY_TALK_GESTURES} = on

; on = what the game lets the companion say on its own (idle talk, taunts in a fight, greetings) is cut off, so that
;      only what the AI says with its own voice is heard. Grunts and cries stay, other characters talk as always.
; off = the companion also says the sentences of the game.
; Counts with the next STATE of the AI, the game does not have to be started anew.
{KEY_MUTE_GAME_LINES} = off

; on = the lips of the companion move while it speaks. That takes a moment longer for every sentence.
; off = the mouth stays shut.
; After changing this, start the server first and then the game: the game only finds lip files that are there when it starts.
{KEY_LIPS} = off

; The lip movement is made by one of two programs. The server takes the first one it finds:
; 1. LipGenerator.exe of the Creation Kit, in <{KEY_LIPGEN_FOLDER}>\\LipGenerator
;    Empty: <game folder>\\Tools\\LipGen
{KEY_LIPGEN_FOLDER} =

; 2. FaceFXWrapper.exe (it comes with Mantella's game mod, in Sound\\Voice\\Processing). The folder it is in.
;    Empty: <game folder>\\Data\\Sound\\Voice\\Processing
{KEY_FACEFX_FOLDER} =

;    FaceFXWrapper.exe needs the file FonixData.cdf of the Creation Kit (Data\\Sound\\Voice\\Processing of the game
;    the Creation Kit was installed for). The file with its folder.
;    Empty: FonixData.cdf in the folder of FaceFXWrapper.exe
{KEY_FONIX_FILE} =

; on = the server listens to the default microphone of Windows. When the player has said something and is quiet again
;      for a second, the WAIT_FOR_EVENT of the AI that is open ends, so that his words reach the AI at once (for a voice
;      app that hands them on to the session that plays the character). Nothing is recorded. Best with a headset, so
;      that the voice of the companion does not come into the microphone.
; off = it does not listen.
{KEY_MIC_WAKE} = off

; Only for {KEY_MIC_WAKE} = on: from how loud on a sound counts as speech, 0.002 (very quiet) to 0.5. The log file shows
; after every sentence how loud it was at the loudest ("MIC the player spoke ..."). Empty: {DEFAULT_MIC_WAKE_LEVEL}
{KEY_MIC_WAKE_LEVEL} =
"""


@dataclass
class CompanionSettings:
    # The folder of the game that is played: the one of Skyrim VR or the one of Skyrim Special Edition, as 'vr' says
    game_folder: str = DEFAULT_GAME_FOLDER
    vr: bool = True
    # ModOrganizer.exe of the game that is played, with its folder (empty = none to start)
    mod_organizer: str = ""
    # Further folders the voice goes into as well, each holding Sound\\Voice\\<plugin> (empty = none)
    voice_also_to: list[str] = field(default_factory=list)
    piper_folder: str = DEFAULT_PIPER_FOLDER
    voice: str = VOICE_PIPER
    piper_voice: str = ""
    xtts_url: str = DEFAULT_XTTS_URL
    xtts_voice: str = DEFAULT_XTTS_VOICE
    # The voice for a mood of the command mood (name of the mood -> voice), empty = always xtts_voice
    xtts_mood_voices: dict[str, str] = field(default_factory=dict)
    xtts_speed: float = DEFAULT_XTTS_SPEED
    xtts_language: str = DEFAULT_XTTS_LANGUAGE
    xtts_start: str = ""
    voice_volume: int = DEFAULT_VOICE_VOLUME
    talk_gestures: bool = True
    mute_game_lines: bool = False
    lips: bool = False
    lipgen_folder: str = ""
    facefx_folder: str = ""
    fonix_file: str = ""
    mic_wake: bool = False
    mic_wake_level: float = DEFAULT_MIC_WAKE_LEVEL


def read_mood_voices(text: str) -> dict[str, str]:
    """Reads xtts_mood_voices ("pleased: aela_froh, annoyed: aela_genervt"; = instead of : works too). Parts without
    a mood or a voice are left out"""
    voices: dict[str, str] = {}
    for part in text.split(","):
        mood, separator, name = part.replace("=", ":").partition(":")
        mood = mood.strip().lower()
        name = name.strip().strip('"').strip()
        if separator != "" and mood != "" and name != "":
            voices[mood] = name
    return voices


def load_settings(file: str = SETTINGS_FILE) -> tuple[CompanionSettings, str]:
    """Reads the settings. A file that is missing is made with its notes, and then everything is as the notes say.

    Returns:
        The settings, and one line for the start of the server that says where they came from
    """
    settings = CompanionSettings()
    if not os.path.isfile(file):
        try:
            with open(file, "w", encoding="utf-8") as opened:
                opened.write(DEFAULT_TEXT)
        except OSError as error:
            return settings, f"{file} could not be made ({error}), so nothing is set"
        return settings, f"{os.path.abspath(file)} (new, made just now)"

    # No interpolation: a folder may hold a % sign
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with open(file, "r", encoding="utf-8-sig") as opened:
            parser.read_file(opened)
    except (OSError, configparser.Error, UnicodeDecodeError) as error:
        return settings, f"{file} could not be read ({error}), so nothing is set"
    if not parser.has_section(SECTION):
        return settings, f"{file} has no part [{SECTION}], so nothing is set"

    def read(key: str) -> str:
        # Someone who copies a folder out of the Explorer gets it with quotation marks around it
        return parser.get(SECTION, key, fallback="").strip().strip('"').strip()

    # A file from before this setting says nothing about it, and then the game is Skyrim VR
    settings.vr = read(KEY_VR).lower() not in OFF_WORDS
    if settings.vr:
        settings.game_folder = read(KEY_GAME_FOLDER) or DEFAULT_GAME_FOLDER
    else:
        settings.game_folder = read(KEY_GAME_FOLDER_SE) or DEFAULT_GAME_FOLDER_SE
    settings.mod_organizer = read(KEY_MOD_ORGANIZER if settings.vr else KEY_MOD_ORGANIZER_SE)
    settings.piper_folder = read(KEY_PIPER_FOLDER) or DEFAULT_PIPER_FOLDER
    # Anything but xtts leaves Piper to speak, a typing mistake too
    settings.voice = VOICE_XTTS if read(KEY_VOICE).lower() == VOICE_XTTS else VOICE_PIPER
    settings.piper_voice = read(KEY_PIPER_VOICE)
    settings.xtts_url = read(KEY_XTTS_URL) or DEFAULT_XTTS_URL
    settings.xtts_voice = read(KEY_XTTS_VOICE) or DEFAULT_XTTS_VOICE
    settings.xtts_mood_voices = read_mood_voices(read(KEY_XTTS_MOOD_VOICES))
    try:
        # A comma is a decimal point for someone who writes German
        settings.xtts_speed = min(max(float(read(KEY_XTTS_SPEED).replace(",", ".")), LOWEST_XTTS_SPEED), HIGHEST_XTTS_SPEED)
    except ValueError:
        settings.xtts_speed = DEFAULT_XTTS_SPEED
    settings.xtts_language = read(KEY_XTTS_LANGUAGE) or DEFAULT_XTTS_LANGUAGE
    settings.xtts_start = read(KEY_XTTS_START)
    settings.voice_also_to = [part.strip().strip('"').strip() for part in read(KEY_VOICE_ALSO_TO).split(";") if part.strip().strip('"').strip() != ""]
    volume_text = read(KEY_VOICE_VOLUME).rstrip("%").strip()
    if volume_text.isdecimal():
        settings.voice_volume = min(max(int(volume_text), LOWEST_VOICE_VOLUME), HIGHEST_VOICE_VOLUME)
    # A file from before this setting says nothing about it, and then the hands move
    talk_text = read(KEY_TALK_GESTURES).lower()
    settings.talk_gestures = talk_text in ON_WORDS or talk_text == ""
    settings.mute_game_lines = read(KEY_MUTE_GAME_LINES).lower() in ON_WORDS
    settings.lips = read(KEY_LIPS).lower() in ON_WORDS
    settings.lipgen_folder = read(KEY_LIPGEN_FOLDER)
    settings.facefx_folder = read(KEY_FACEFX_FOLDER)
    settings.fonix_file = read(KEY_FONIX_FILE)
    settings.mic_wake = read(KEY_MIC_WAKE).lower() in ON_WORDS
    try:
        settings.mic_wake_level = min(max(float(read(KEY_MIC_WAKE_LEVEL).replace(",", ".")), LOWEST_MIC_WAKE_LEVEL), HIGHEST_MIC_WAKE_LEVEL)
    except ValueError:
        pass
    return settings, os.path.abspath(file)
