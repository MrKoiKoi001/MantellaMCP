"""Writes the game state as a few short lines for the AI.

The AI asks for the state many times while playing, and every answer stays in its conversation.
In a voice chat that conversation is full after a while. So the answer is plain text with only what
the AI needs to decide, instead of the whole state as JSON.
"""
from typing import Any

from src.companion.command_queue import describe_silence
from src.companion.companion_constants import companion_constants as consts
from src.companion.game_state import (LEAD_WAITING, LEAD_WALKING, MERCHANT_IS_CLOSED, MERCHANT_IS_NONE, ITEM_KINDS_BY_GROUP, GAME_PROTOCOL, PLUGIN_VERSION_WITH_SIGHT, VISIBLE_HALF_ANGLE_DEGREES, ITEM_GROUPS, KEY_INVENTORY_CORPSE, KEY_INVENTORY_OWN, KEY_INVENTORY_PLAYER,
                                      MAX_INVENTORY_ITEMS, OTHER_ITEM_GROUP, PLACE_DOOR, PLACE_MARKER,
                                      TARGET_BEHIND_DOOR, TARGET_ELSEWHERE, THING_CONTAINER, THING_FURNITURE, THING_ITEM,
                                      SPACE_SLOPE, SPACE_WALL, PLUGIN_VERSION_WITH_SENSES, SENSE_CLOSE, SENSE_HEARD)

DEGREES_PER_DIRECTION: float = 45.0
# About how far around the player the game has loaded the ground and the walls outdoors. Rays find nothing beyond that
SPACE_LOADED_METERS: int = 120
# Clockwise, starting straight ahead of whoever looks
RELATIVE_DIRECTIONS: list[str] = ["ahead", "ahead-right", "right", "behind-right", "behind", "behind-left", "left", "ahead-left"]
# Clockwise, starting in the north
COMPASS_DIRECTIONS: list[str] = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]
# A long journal must not fill the conversation of the AI. Tracked quests come first, so they are the ones that stay
MAX_QUEST_LINES: int = 8
MAX_MISCELLANEOUS_OBJECTIVES: int = 6
OBJECTIVE_SEPARATOR: str = "; "
# The lists 'Nearby' and 'Things' have this many lines at most each, unless the AI asked for another number
DEFAULT_MAX_LINES: int = 10
# A long list of places must not fill the conversation of the AI either. The game sends the nearest ones first
MAX_PLACE_MARKERS: int = 6
MAX_PLACE_DOORS: int = 6
# Up to this age a line that was heard is given in seconds, after that in minutes
MAX_AGE_IN_SECONDS: int = 90
SECONDS_PER_MINUTE: int = 60
# The ref_id every game gives the player
PLAYER_REF_ID: str = "00000014"


def relative_direction(angle_degrees: float) -> str:
    """Where something is, seen from someone. 0 = straight ahead, negative = to the left, positive = to the right"""
    return _direction(angle_degrees, RELATIVE_DIRECTIONS)


def compass_direction(angle_degrees: float) -> str:
    """Direction on the map. 0 = north, 90 = east"""
    return _direction(angle_degrees, COMPASS_DIRECTIONS)


def _direction(angle_degrees: float, names: list[str]) -> str:
    # Half a step is added so that 'ahead' reaches from -22.5 to 22.5 degrees
    step = int((angle_degrees % 360.0 + DEGREES_PER_DIRECTION / 2.0) // DEGREES_PER_DIRECTION)
    return names[step % len(names)]


# view: the top of the picture reaches this part of its height above the level of the eyes (see VIEW_PART_ABOVE in the
# plugin of the game mod), so the row at that part from the top is the one that looks straight ahead
VIEW_PART_ABOVE: float = 0.4
VIEW_TERRAIN_LETTERS: dict[str, str] = {"wall": "W", "roof": "R", "water": "A"}


def _describe_view_cell(cell: dict[str, Any]) -> str:
    """One cell of the picture: the nearest characters and things in it, and behind them the ground, wall or ceiling"""
    parts = [f"{entry['label']}:{entry['meters']}" for entry in cell.get("entries", [])]
    terrain = cell.get("terrain")
    meters = cell.get("meters", 0)
    # What the ray met only counts if it lies behind the last thing in front of it: a door is its own wall
    if terrain is not None and (len(parts) == 0 or meters > cell["entries"][-1]["meters"]):
        parts.append(str(meters) if terrain == "ground" else f"{VIEW_TERRAIN_LETTERS.get(terrain, 'W')}:{meters}")
    if len(parts) > 1:
        return "(" + ",".join(parts) + ")"
    return parts[0] if len(parts) == 1 else ""


def _describe_view_in_words(view: dict[str, Any]) -> str:
    """What matters most in the picture, as a sentence: where the ground drops away, and the wall straight ahead"""
    columns = view["columns"]
    rows = view["rows"]
    cells = view["cells"]
    third = max(columns // 3, 1)
    sectors = (("to your left", range(0, third)), ("ahead", range(third, columns - third)), ("to your right", range(columns - third, columns)))
    drops: list[str] = []
    for words, sector_columns in sectors:
        nearest: int | None = None
        for column in sector_columns:
            ground_before = 0
            # From the feet upwards: ground, ground, and then nothing or ground far below
            for row in range(rows - 1, -1, -1):
                cell = cells[row][column]
                if cell.get("drop"):
                    nearest = ground_before if nearest is None else min(nearest, ground_before)
                    break
                if cell.get("terrain") != "ground":
                    break
                ground_before = cell.get("meters", 0)
        if nearest is not None:
            drops.append(f"{words} {'right at your feet' if nearest == 0 else f'about {nearest} m away'}")
    sentences = [("The ground drops away " + ", ".join(drops) + ".") if len(drops) > 0 else "No drop in view."]
    waters: list[str] = []
    for words, sector_columns in sectors:
        water_meters = [cells[row][column]["meters"] for row in range(rows) for column in sector_columns if cells[row][column].get("terrain") == "water"]
        if len(water_meters) > 0:
            waters.append(f"{words} {'right at your feet' if min(water_meters) == 0 else f'about {min(water_meters)} m away'}")
    if len(waters) > 0:
        sentences.append("Water " + ", ".join(waters) + ".")
    level_row = min(rows - 1, int(rows * VIEW_PART_ABOVE))
    walls = [cells[level_row][column]["meters"] for column in sectors[1][1] if cells[level_row][column].get("terrain") == "wall"]
    if len(walls) > 0:
        sentences.append(f"Straight ahead a wall about {min(walls)} m away.")
    else:
        sentences.append("Straight ahead no wall at eye level.")
    return " ".join(sentences)


SIGHT_WEATHERS_IN_THE_WAY: tuple[str, ...] = ("rain", "snow", "fog", "dense fog", "snowstorm")
MINUTES_PER_HOUR: int = 60


def describe_sight(sight: dict[str, Any]) -> str:
    """How far the companion sees right now, with what shortens it: 'Sight from you: about 25 m (fog, night).'"""
    reasons: list[str] = []
    if sight.get("indoors"):
        if sight.get("light") == "dark":
            reasons.append("a dark place")
    else:
        if sight.get("weather") in SIGHT_WEATHERS_IN_THE_WAY:
            reasons.append(sight["weather"])
        if sight.get("time_percent", 100) < 100:
            hour = sight.get("minutes", 0) / MINUTES_PER_HOUR
            reasons.append("dusk" if 18 <= hour < 21 else ("dawn" if 4 <= hour < 7 else "night"))
    if sight.get("torch"):
        reasons.append("by torchlight")
    return f"Sight from you: about {sight['meters']} m" + (f" ({', '.join(reasons)})" if len(reasons) > 0 else "") + "."


def describe_view(view: Any) -> list[str]:
    """The picture in front of the companion as lines of text: a line that explains it, one line per row of cells,
    the legend and a sentence about drops and walls"""
    if not isinstance(view, dict):
        return ["View: the game sent none. Its game mod, or the plugin of the game mod (KI_MCP_Gefaehrte.dll, interface version 28), "
                "is older than this, or your character is not in the loaded area."]
    lines = [f"View from you ({view['degrees']} degrees wide, {view['columns']}x{view['rows']}): top row = up, bottom row = the ground at your feet, "
             "left = your left. In a cell a plain number = ground that many meters away, W = wall, R = roof or ceiling, A = water, "
             "C = creature, O = object (see the legend), the number behind a colon = meters from you along the ground, "
             f"empty = nothing within {view['range_meters']} m, (...) = several in one cell, the nearest first:"]
    for cells in view["cells"]:
        lines.append(",".join(_describe_view_cell(cell) for cell in cells))
    if len(view["legend"]) > 0:
        lines.append("Legend:")
    for entry in view["legend"]:
        if entry["is_creature"]:
            note = "the player" if entry["player"] else ("dead" if entry["dead"] else ("hostile" if entry["hostile"] else ""))
        else:
            note = entry["kind"]
        lines.append(f"{entry['label']} {entry['name']} {entry['ref_id']}" + (f", {note}" if note != "" else ""))
    lines.append("In words: " + _describe_view_in_words(view))
    return lines


def describe_state(state_result: dict[str, Any]) -> str:
    """Returns the result of CompanionCommandQueue.get_state as text for the AI"""
    lines: list[str] = []
    state = state_result.get("state")
    is_connected = bool(state_result.get("connected"))
    if not is_connected:
        silent_seconds = state_result.get("silent_seconds")
        if isinstance(silent_seconds, (int, float)):
            # The game was there before: it stands still (a menu, a loading screen) or was closed
            lines.append(describe_silence(silent_seconds))
        else:
            lines.append("The game is not connected. Is Skyrim running with a loaded save?")
    if not isinstance(state, dict):
        if is_connected:
            lines.append("The game has not sent its state yet. Ask again in a moment.")
        return "\n".join(lines)

    mod_protocol = state.get("protocol")
    if mod_protocol is not None and mod_protocol != GAME_PROTOCOL:
        lines.append(f"Warning: the game mod and this server do not fit together (the mod speaks protocol {mod_protocol}, "
                     f"the server protocol {GAME_PROTOCOL}). Parts of what follows can be missing or wrong. "
                     "Tell the player to build and install the game mod again (build.py --install) and to restart the server.")
    if not bool(state_result.get("fresh")):
        age = state_result.get("state_age_seconds")
        if is_connected:
            lines.append(f"The game did not answer in time. What follows is {age} seconds old:")
        else:
            lines.append(f"Last known state, {age} seconds old:")

    lines.append(_describe_place(state))
    player_line = _describe_player(state.get("player"))
    if player_line != "":
        lines.append(player_line)
    player_horse_line = _describe_player_horse(state.get("player_horse"), state.get("player"))
    if player_horse_line != "":
        lines.append(player_horse_line)
    nearby = state.get("nearby")
    if not isinstance(nearby, list):
        nearby = []
    things = state.get("things")
    if not isinstance(things, list):
        things = []
    places = state.get("places")
    if not isinstance(places, list):
        places = []
    # Whether the game measured the lists below from the companion instead of from the player
    is_from_companion = bool(state.get("around_companion"))
    lines.append(_describe_companion(state.get("companion"), nearby + things + places))
    horse_line = _describe_horse(state.get("horse"), state.get("companion"))
    if horse_line != "":
        lines.append(horse_line)
    # The commands that wait for each other (see command_chain.py)
    queue_text = str(state_result.get("queue") or "")
    if queue_text != "":
        lines.append(f"Queue: {queue_text}")
    gear_line = _describe_gear(state.get("player"), state.get("companion"))
    if gear_line != "":
        lines.append(gear_line)
    speaking_seconds = state_result.get("speaking_seconds")
    if isinstance(speaking_seconds, int) and not isinstance(speaking_seconds, bool) and speaking_seconds > 0:
        lines.append(f"You are still speaking in the game, for about {speaking_seconds} s: say nothing to the player until that is over.")
    reports = state_result.get("reports")
    if isinstance(reports, list) and len(reports) > 0:
        lines.append("Since your last STATE: " + " ".join(str(report) for report in reports))
    max_lines = state_result.get("max_lines")
    if not isinstance(max_lines, int) or isinstance(max_lines, bool) or max_lines < 1:
        max_lines = DEFAULT_MAX_LINES
    if state_result.get("stats_wanted"):
        lines.extend(_describe_stats(state.get("player_stats"), state.get("companion_stats")))
    elif state_result.get("stats_missed"):
        lines.append("The game did not send the stats in time. Ask again.")
    companion = state.get("companion")
    if is_from_companion and isinstance(companion, dict) and not companion.get("nearby"):
        lines.append("The lists below show the place you are in. The player is not there, so the game has not loaded it: "
                     "you only get what it keeps of the place in memory. That is the characters who live there and the doors, "
                     "hardly any furniture or loose things, and no bandits or animals. Do not take an empty list for an empty place.")
    elif is_from_companion:
        lines.append("The lists below show what is around you, not around the player.")
    elif state_result.get("around_wanted"):
        lines.append("The game listed what is around the player: your character is not close enough to look around on its own.")
    # How far the companion sees, wherever something is told that it sees
    sight = state.get("sight")
    if isinstance(sight, dict) and (state_result.get("visible_wanted") or state_result.get("space_wanted") or state_result.get("view_wanted")):
        lines.append(describe_sight(sight))
    # 'visible': the game has left out the characters the viewer cannot see. The things are left out here, by their direction
    is_visible_only = bool(state_result.get("visible_wanted")) and bool(state.get("visible_only"))
    if is_visible_only:
        viewer = "you" if is_from_companion else "the player"
        # Doors and places: the plugin of the game mod leaves out the ones behind walls, if it is new enough.
        # The ones that do not lie in front are left out here in any case
        has_sight = int(state.get("plugin_version") or 0) >= PLUGIN_VERSION_WITH_SIGHT
        walls_note = "with no wall in between" if has_sight else "(the plugin of the game mod is too old to check walls for them)"
        lines.append(f"Only what {viewer} can see: characters in front of {viewer} with no wall in between, "
                     f"doors and places in front {walls_note}, "
                     f"things within {VISIBLE_HALF_ANGLE_DEGREES} degrees left and right (for things walls are not checked).")
        if is_from_companion and state.get("quick") is True and int(state.get("plugin_version") or 0) >= PLUGIN_VERSION_WITH_SENSES:
            lines.append("Among the characters are also those you notice without seeing them: 'close' = within about 2 meters of you, "
                         "wherever they stand, and 'heard (not seen)' = you hear them (the louder they are, the further; walls dampen it). "
                         "Of someone you only hear, your character knows that something is there and roughly where, not who it is.")
        things = [thing for thing in things if abs(thing.get("angle_degrees", 0)) <= VISIBLE_HALF_ANGLE_DEGREES]
        places = [place for place in places if abs(place.get("angle_degrees", 0)) <= VISIBLE_HALF_ANGLE_DEGREES]
        # No further than the companion sees in this weather and light. The plugin has done that for characters and places
        if is_from_companion and isinstance(sight, dict):
            things = [thing for thing in things if thing.get("distance_meters", 0) <= sight["meters"]]
    elif state_result.get("visible_wanted"):
        lines.append("The game could not check what can be seen (inside a place it has not loaded, or an older game mod). "
                     "The lists below hold everything around.")
    # Traps come before everything else around, so that a warning does not get lost in a long list
    traps = state.get("traps")
    if isinstance(traps, list):
        if is_visible_only:
            traps = [trap for trap in traps if abs(trap.get("angle_degrees", 0)) <= VISIBLE_HALF_ANGLE_DEGREES]
        if len(traps) > 0:
            lines.append("Traps:")
            for trap in traps:
                lines.append(f"{trap.get('ref_id')} {trap.get('name')}, trap, {_describe_position(trap, is_from_companion)}")
    find_wanted = state_result.get("find_wanted")
    if isinstance(find_wanted, str) and find_wanted != "":
        lines.extend(_describe_found(find_wanted, state.get("found_for"), state.get("found"), is_from_companion))
    elif state_result.get("find_missed"):
        lines.append("The game did not send what it found in time. Ask again.")
    if state_result.get("space_wanted"):
        space_line = _describe_space(state.get("space"), state.get("space_look"), str(state_result.get("space_direction_wanted") or ""),
                                     state_result.get("space_meters_wanted") or 0)
        space_look = state.get("space_look")
        if isinstance(sight, dict) and isinstance(space_look, dict) and space_look.get("meters", 0) >= sight["meters"]:
            space_line += f" The rays end where your sight ends, at about {sight['meters']} m: 'open' only means that you see nothing in the way up to there."
        lines.append(space_line)
    elif state_result.get("space_missed"):
        lines.append("The game did not send the space around you in time. Ask again.")
    if state_result.get("view_wanted"):
        lines.extend(describe_view(state.get("view")))
    elif state_result.get("view_missed"):
        lines.append("The game did not send the view in time. Ask again.")
    if len(nearby) == 0:
        lines.append("Nearby: nobody")
    else:
        lines.append("Nearby:")
        for character in nearby[:max_lines]:
            lines.append(_describe_nearby_character(character, is_from_companion))
    # Only when the AI asked for them: furniture and containers before loose items, each nearest first
    if state_result.get("things_wanted"):
        shown_things = sorted(things, key=lambda thing: (thing.get("kind") == THING_ITEM, thing.get("distance_meters", 0)))
        if len(shown_things) == 0:
            lines.append("Things: nothing within about 10 meters" + (" of you" if is_from_companion else ""))
        else:
            lines.append("Things:")
            for thing in shown_things[:max_lines]:
                lines.append(_describe_thing(thing, is_from_companion))
    elif state_result.get("things_missed"):
        lines.append("The game did not send the things in time. Ask again.")
    lines.extend(_describe_places(places if is_visible_only else state.get("places"), is_from_companion))
    lines.extend(_describe_quests(state.get("quests"), is_from_companion))
    lines.extend(_describe_events(state_result.get("events")))
    lines.extend(_describe_heard(state_result.get("heard"), state.get("companion")))
    wanted = state_result.get("inventory_wanted")
    item_filter = state_result.get("inventory_filter")
    if item_filter in (consts.FILTER_FAVORITES, consts.FILTER_EQUIPPED):
        # A short list, eg to switch weapons in a fight without reading the whole inventory
        if wanted in (consts.INVENTORY_OWN, consts.INVENTORY_BOTH):
            lines.append(_describe_filtered_items("You", state.get(KEY_INVENTORY_OWN), item_filter))
        if wanted in (consts.INVENTORY_PLAYER, consts.INVENTORY_BOTH):
            lines.append(_describe_filtered_items("The player", state.get(KEY_INVENTORY_PLAYER), item_filter))
    else:
        if wanted in (consts.INVENTORY_OWN, consts.INVENTORY_BOTH):
            lines.extend(_describe_inventory("Your inventory", state.get(KEY_INVENTORY_OWN)))
            lines.extend(_describe_spells(state.get("spells")))
        if wanted in (consts.INVENTORY_PLAYER, consts.INVENTORY_BOTH):
            lines.extend(_describe_inventory("The player's inventory", state.get(KEY_INVENTORY_PLAYER)))
    corpse_wanted = state_result.get("corpse_wanted")
    if isinstance(corpse_wanted, str) and corpse_wanted != "":
        lines.extend(_describe_corpse(corpse_wanted, state.get("corpse"), state.get(KEY_INVENTORY_CORPSE)))
    merchant_wanted = state_result.get("merchant_wanted")
    if isinstance(merchant_wanted, str) and merchant_wanted != "":
        lines.extend(_describe_merchant(merchant_wanted, state.get("merchant")))
    if state_result.get("inventory_missed"):
        lines.append("The game did not send the inventory in time. Ask again.")
    read_wanted = state_result.get("read_wanted")
    if isinstance(read_wanted, str) and read_wanted != "":
        lines.extend(_describe_book(read_wanted, state.get("book_for"), state.get("book")))
    elif state_result.get("read_missed"):
        lines.append("The game did not send the page in time. Ask again.")
    return "\n".join(lines)


def _describe_quests(quests: Any, is_from_companion: bool = False) -> list[str]:
    """The open quests of the journal. No lines at all if the game could not tell them (its SKSE plugin is missing)

    Args:
        is_from_companion: Whether the game measured where the targets are from the companion instead of from the player
    """
    if not isinstance(quests, list):
        return []
    named_quests = [quest for quest in quests if not quest.get("miscellaneous")]
    miscellaneous_objectives: list[str] = []
    for quest in quests:
        if quest.get("miscellaneous"):
            miscellaneous_objectives.extend(_objective_texts(quest, is_from_companion))
    if len(named_quests) == 0 and len(miscellaneous_objectives) == 0:
        return ["Quests: none"]

    lines: list[str] = ["Quests:"]
    for quest in named_quests[:MAX_QUEST_LINES]:
        title = str(quest.get("name"))
        if quest.get("tracked"):
            title += " (tracked)"
        lines.append(f"- {title}: {OBJECTIVE_SEPARATOR.join(_objective_texts(quest, is_from_companion))}")
    left_out = len(named_quests) - MAX_QUEST_LINES
    if left_out > 0:
        lines.append(f"- and {left_out} more")
    if len(miscellaneous_objectives) > 0:
        shown = miscellaneous_objectives[:MAX_MISCELLANEOUS_OBJECTIVES]
        left_out = len(miscellaneous_objectives) - len(shown)
        more = f"{OBJECTIVE_SEPARATOR}and {left_out} more" if left_out > 0 else ""
        lines.append(f"- Miscellaneous: {OBJECTIVE_SEPARATOR.join(shown)}{more}")
    return lines


def _objective_texts(quest: dict[str, Any], is_from_companion: bool = False) -> list[str]:
    """The texts of the open objectives of a quest. An objective whose target the game knows gets it in brackets behind it"""
    texts: list[str] = [str(objective) for objective in quest.get("objectives", [])]
    for target in quest.get("targets", []):
        place = target.get("objective")
        if isinstance(place, int) and 0 <= place < len(texts):
            texts[place] += f" [{_describe_target(target, is_from_companion)}]"
    return texts


def _describe_target(target: dict[str, Any], is_from_companion: bool = False) -> str:
    """Where the target of an objective is: what the compass of the game points to.
    With the ref_id to walk to if the game sent it: of the target itself, or of the door to it"""
    name = str(target.get("name", "")).strip()
    title = "target" if name == "" else f"target {name}"
    place = str(target.get("place", "")).strip()
    if target.get("kind") == TARGET_ELSEWHERE:
        return f"{title}: not in this area" + ("" if place == "" else f", in {place}")
    where = _describe_position(target, is_from_companion)
    ref_id = str(target.get("ref_id", ""))
    if target.get("kind") == TARGET_BEHIND_DOOR:
        door = "a door" if place == "" else f"the door to {place}"
        if ref_id != "":
            door += f" {ref_id}"
        return f"{title}: behind {door}, {where}"
    if ref_id != "":
        title += f" {ref_id}"
    return f"{title}: {where}"


def _describe_places(places: Any, is_from_companion: bool = False) -> list[str]:
    """Map markers and doors around the player, seen from the player (or both from the companion, if the game measured
    from there). After each name its ref_id for the command move_to, if the game sent it.
    No lines at all if the game sent no places"""
    if not isinstance(places, list):
        return []
    lines: list[str] = []
    for title, kind, limit in (("Places", PLACE_MARKER, MAX_PLACE_MARKERS), ("Doors", PLACE_DOOR, MAX_PLACE_DOORS)):
        texts: list[str] = []
        for place in places:
            if place.get("kind") != kind or len(texts) >= limit:
                continue
            text = str(place.get("name"))
            if "ref_id" in place:
                text += f" {place['ref_id']}"
            if "type" in place:
                text += f" ({place['type']})"
            texts.append(f"{text} {_describe_where(place)}")
        if len(texts) > 0:
            lines.append(f"{title}{' (from you)' if is_from_companion else ''}: {', '.join(texts)}")
    return lines


def _describe_gear(player: Any, companion: Any) -> str:
    """What the companion holds and how much gold both have, as far as the game sent it"""
    parts: list[str] = []
    if isinstance(companion, dict):
        if "holds" in companion:
            parts.append("you hold " + (" and ".join(companion["holds"]) if len(companion["holds"]) > 0 else "nothing"))
        if "gold" in companion:
            parts.append(f"your gold {companion['gold']}")
    if isinstance(player, dict) and "gold" in player:
        parts.append(f"the player's gold {player['gold']}")
    if len(parts) == 0:
        return ""
    return "Gear: " + ", ".join(parts) + _describe_hands(companion)


def _describe_hands(companion: Any) -> str:
    """A measurement for the companion that boxes although it holds its bow (see KEY_COMPANION_HANDS), as a line of its own"""
    hands = companion.get("hands") if isinstance(companion, dict) else None
    if not isinstance(hands, dict):
        return ""
    return (f"\nHands (test): the game has {hands['equipped_right']} right and {hands['equipped_left']} left (7 = bow, 12 = crossbow, 0 = nothing), "
            f"the animation shows {hands['shown_right']} right and {hands['shown_left']} left, weapon {'drawn' if hands['drawn'] else 'not drawn'}. "
            "If you box although you hold your bow, tell the player these numbers.")


def _describe_spells(spells: Any) -> list[str]:
    """One line with the spells the companion knows, each with its ID for the command cast_spell.
    Nothing from a game mod that does not know spells yet"""
    if not isinstance(spells, list):
        return []
    if len(spells) == 0:
        return ["Spells you know: none. Read a spell tome to learn one (equip on the tome)."]
    return ["Spells you know (cast_spell): " + ", ".join(f"{spell.get('name')} {spell.get('id')}" for spell in spells)]


def _describe_filtered_items(owner: str, inventory: Any, item_filter: str) -> str:
    """One line with the favorites of a character, or with what it wears and holds: name, ID and kind of each item.

    Args:
        owner: 'You' or 'The player'
        item_filter: FILTER_FAVORITES or FILTER_EQUIPPED. The game mod may have sent the whole inventory all the same
    """
    is_own = owner == "You"
    if item_filter == consts.FILTER_FAVORITES:
        title = "Your favorites" if is_own else "The player's favorites"
        flag = "favorite"
    else:
        title = "You wear and hold" if is_own else "The player wears and holds"
        flag = "equipped"
    if not isinstance(inventory, dict):
        return f"{title}: the game did not send it."
    texts: list[str] = []
    for item in inventory.get("items", []):
        if not item.get(flag):
            continue
        kind = item.get("kind") or ITEM_KINDS_BY_GROUP.get(str(item.get("group")), "other")
        if item_filter == consts.FILTER_FAVORITES and item.get("equipped"):
            kind += ", equipped"
        text = f"{item.get('name')} {item.get('id')} ({kind})"
        if item.get("count", 1) != 1:
            text += f" x{item['count']}"
        texts.append(text)
    if len(texts) == 0:
        if item_filter == consts.FILTER_FAVORITES and is_own:
            return f"{title}: none. Mark a weapon, a shield, a piece of armor or your arrows with the command favorite."
        return f"{title}: nothing."
    return f"{title}: {', '.join(texts)}"


def _describe_inventory(title: str, inventory: Any) -> list[str]:
    """One line per kind of item (weapons, potions ...). After each item its ID for the commands equip, unequip, give and take"""
    if not isinstance(inventory, dict):
        return [f"{title}: the game did not send it."]
    items = inventory.get("items", [])
    if len(items) == 0:
        return [f"{title}: empty"]
    lines: list[str] = [f"{title}:"]
    for group in list(ITEM_GROUPS.values()) + [OTHER_ITEM_GROUP]:
        texts: list[str] = []
        for item in items:
            if item.get("group") != group:
                continue
            text = f"{item.get('name')} {item.get('id')}"
            if item.get("count", 1) != 1:
                text += f" x{item['count']}"
            marks = [mark for mark, is_set in (("equipped", item.get("equipped")), ("favorite", item.get("favorite"))) if is_set]
            if len(marks) > 0:
                text += f" ({', '.join(marks)})"
            texts.append(text)
        if len(texts) > 0:
            lines.append(f"- {group}: {', '.join(texts)}")
    total = inventory.get("total", 0)
    if total > MAX_INVENTORY_ITEMS:
        lines.append(f"- The list is cut off: only the first {MAX_INVENTORY_ITEMS} of {total} kinds of items were checked.")
    return lines


def _describe_corpse(wanted_ref_id: str, corpse: Any, inventory: Any) -> list[str]:
    """What the dead character carries or the container holds that the AI asked about. After each item its ID for the command loot"""
    if not isinstance(corpse, dict) or corpse.get("ref_id") != wanted_ref_id:
        return [f"There is no dead character and no container with the ref_id {wanted_ref_id} around. "
                "Take the ref_id from the dead or the containers in 'Nearby'."]
    name = f"{corpse.get('name')} {wanted_ref_id}"
    if corpse.get("locked"):
        return [f"{name} is locked."]
    if corpse.get("container"):
        lines = _describe_inventory(f"{name} holds", inventory)
        # The game may not have filled a container nobody has opened yet
        return lines if len(lines) > 1 else [f"{name}: the game lists nothing in it."]
    lines = _describe_inventory(f"The body of {name} carries", inventory)
    return lines if len(lines) > 1 else [f"The body of {name} carries nothing."]


def _describe_trade_items(items: list[dict[str, Any]]) -> list[str]:
    """One line per kind of item. After each item its ID, how many there are if not one, and the price of one piece"""
    lines: list[str] = []
    for group in list(ITEM_GROUPS.values()) + [OTHER_ITEM_GROUP]:
        texts: list[str] = []
        for item in items:
            if item.get("group") != group:
                continue
            text = f"{item.get('name')} {item.get('id')}"
            if item.get("count", 1) != 1:
                text += f" x{item['count']}"
            texts.append(f"{text} {item.get('price')} gold")
        if len(texts) > 0:
            lines.append(f"- {group}: {', '.join(texts)}")
    return lines


def _describe_merchant(wanted_ref_id: str, merchant: Any) -> list[str]:
    """What the merchant the AI asked about offers, and what the companion could sell to it, for the commands buy and sell"""
    if not isinstance(merchant, dict) or merchant.get("ref_id") != wanted_ref_id:
        return [f"The game told nothing about a merchant with the ref_id {wanted_ref_id}: there is no such character around, or the "
                "game mod is too old to know merchants. Take the ref_id from 'Nearby'."]
    name = f"{merchant.get('name')} {wanted_ref_id}"
    if merchant.get("status") == MERCHANT_IS_NONE:
        return [f"{name} is no merchant."]
    hours = f"from {merchant.get('start_hour')} to {merchant.get('end_hour')} o'clock"
    if merchant.get("status") == MERCHANT_IS_CLOSED:
        head = f"{name} does not trade at this hour, only {hours}."
    else:
        head = f"{name} trades ({hours})."
    lines: list[str] = [f"{head} Gold: the merchant has {merchant.get('gold')}, you have {merchant.get('own_gold')}."]
    wares = merchant.get("wares", [])
    if len(wares) == 0:
        lines.append("Wares: the game lists none. It may not have filled the chest of a merchant the player has never traded with.")
    else:
        lines.append("Wares, each with its ID and the price of one piece, for the command buy:")
        lines.extend(_describe_trade_items(wares))
        if merchant.get("ware_total", 0) > len(wares):
            lines.append(f"- The list is cut off: only {len(wares)} of {merchant['ware_total']} kinds of wares are shown.")
    sellable = merchant.get("sellable", [])
    if len(sellable) > 0:
        lines.append("What you could sell here (nothing you wear or hold), each with the price one piece brings, for the command sell:")
        lines.extend(_describe_trade_items(sellable))
        if merchant.get("sell_total", 0) > len(sellable):
            lines.append(f"- The list is cut off: only {len(sellable)} of {merchant['sell_total']} kinds of things are shown.")
    else:
        lines.append("You carry nothing this merchant would buy.")
    return lines


def _describe_heard(heard: Any, companion: Any) -> list[str]:
    """What the characters in the game said since the AI asked the last time. No lines at all if that is nothing"""
    if not isinstance(heard, list) or len(heard) == 0:
        return []
    own_ref_id = companion.get("ref_id") if isinstance(companion, dict) else None
    lines: list[str] = ["Heard:"]
    for line in heard:
        speaker = "You" if own_ref_id is not None and line.get("ref_id") == own_ref_id else line.get("name")
        lines.append(f"- {_describe_age(line.get('seconds_ago', 0))}, {speaker}: {line.get('text')}")
    return lines


def describe_wait(result: dict[str, Any], tool_name: str) -> str:
    """The answer to WAIT_FOR_EVENT: whether something woke the AI, what happened and was said since it asked the last
    time, and what to do next (see CompanionCommandQueue.wait_for_event for the entries of the result)"""
    waited = round(float(result.get("waited_seconds") or 0.0))
    if result.get("taken_over"):
        return (f"This {tool_name} is over after {waited} s without news for you: a newer {tool_name} of yours has taken over and waits now. "
                f"Say nothing about this, and do not call {tool_name} again because of this answer.")
    state = result.get("state")
    reports = result.get("reports")
    report_lines = ["What became of what you started: " + " ".join(str(report) for report in reports)] if isinstance(reports, list) and len(reports) > 0 else []
    speaking_seconds = result.get("speaking_seconds")
    speech_lines: list[str] = []
    if result.get("speech_over"):
        speech_lines.append("You have finished speaking in the game: now you can talk to the player again.")
    elif isinstance(speaking_seconds, int) and speaking_seconds > 0:
        speech_lines.append(f"You are still speaking in the game, for about {speaking_seconds} s: say nothing to the player until that is over.")
    news = (report_lines + _describe_events(result.get("events"))
            + _describe_heard(result.get("heard"), state.get("companion") if isinstance(state, dict) else None))
    if result.get("player_woke"):
        head = (f"The player has said something to you (after {waited} s of waiting): his words reach you only once your "
                "turn is over.")
    elif result.get("woken") and len(news) > 0:
        head = f"Something happened (after {waited} s of waiting)."
    elif result.get("woken"):
        head = f"Your sentence is over (after {waited} s of waiting)."
    elif len(news) > 0:
        head = f"Nothing that needs you happened in {waited} s. What went on meanwhile, for you to know:"
    else:
        head = f"Nothing happened in {waited} s."
    if not result.get("connected"):
        head += " The game is not connected right now (not running, in a menu or at a loading screen)."
    if result.get("player_woke"):
        tail = (f"End your turn now: write a single '.' and do not call {tool_name}. When his words have come, answer him "
                f"and then call {tool_name} again.")
    elif result.get("woken") and len(news) > 0:
        tail = (f"React as your character if this is worth a word or a deed (a command goes into 'command' of your next {tool_name}, "
                f"not into a call of its own), then call {tool_name} again.")
    elif result.get("woken"):
        tail = f"Go on with what you wanted to tell the player, if anything, then call {tool_name} again."
    else:
        tail = f"Say nothing about this and call {tool_name} again."
    return "\n".join([head] + speech_lines + news + [tail])


def _describe_events(events: Any) -> list[str]:
    """What happened in the game since the AI asked the last time, each with how long ago and the time of day in the
    game. No lines at all if that is nothing"""
    if not isinstance(events, list) or len(events) == 0:
        return []
    lines: list[str] = ["Events:"]
    for event in events:
        game_time = str(event.get("game_time") or "")
        when = _describe_age(event.get("seconds_ago", 0)) + (f" ({game_time})" if game_time != "" else "")
        lines.append(f"- {when}: {event.get('text')}")
    return lines


def _describe_book(wanted_id: str, book_for: Any, book: Any) -> list[str]:
    """The page of a book or a note the AI asked to read"""
    if not isinstance(book_for, str) or book_for == "":
        return ["The game mod cannot read books yet: that needs its plugin with interface version 17 (KI_MCP_Gefaehrte.dll) "
                "and the game mod built with it."]
    if not isinstance(book, dict):
        return [f"'{wanted_id}' is not a book or a note. Take the ID of a book from an inventory ('Books'), from 'Things' or from 'Events'."]
    title = f"'{book.get('title')}' ({book.get('kind')}, ID {book.get('id')})"
    pages = book.get("pages", 0)
    if pages == 0 or str(book.get("text") or "") == "":
        return [f"{title} has no text to read."]
    page = book.get("page", 1)
    lines = [f"Reading {title}, page {page} of {pages}:", str(book.get("text"))]
    if page < pages:
        lines.append(f"More: STATE with read '{book.get('id')}' and page {page + 1}.")
    return lines


def _describe_age(seconds: int) -> str:
    if seconds <= MAX_AGE_IN_SECONDS:
        return f"{seconds} s ago"
    return f"{round(seconds / SECONDS_PER_MINUTE)} min ago"


def _describe_place(state: dict[str, Any]) -> str:
    place = str(state.get("location", "Unknown place"))
    if "indoors" in state:
        place += f" ({'indoors' if state['indoors'] else 'outdoors'})"
    if "time" in state:
        place += f", {state['time']}"
    # Indoors nobody sees the weather
    if "weather" in state and state.get("indoors") is False:
        place += f", {state['weather']}"
    # Which SKSE plugin runs in the game (its interface version), so that a test can tell the build (Koi's wish)
    if int(state.get("plugin_version") or 0) > 0:
        place += f", plugin {state['plugin_version']}"
    return place


def _describe_player(player: Any) -> str:
    if not isinstance(player, dict):
        return ""
    parts: list[str] = []
    if "health_percent" in player:
        parts.append(f"health {player['health_percent']}%")
    if "in_combat" in player:
        parts.append("fighting" if player["in_combat"] else "not fighting")
    if player.get("weapon_drawn"):
        parts.append("weapon drawn")
    if player.get("sneaking"):
        parts.append("sneaking")
    if player.get("sleeping"):
        parts.append("lying asleep")
    elif player.get("riding"):
        parts.append(_describe_riding(player))
    elif player.get("sitting"):
        parts.append(_describe_sitting(player))
    if "facing_degrees" in player:
        parts.append(f"faces {compass_direction(player['facing_degrees'])}")
    if "position" in player:
        parts.append("position " + ",".join(str(coordinate) for coordinate in player["position"]))
    name = str(player.get("name", "")).strip()
    title = "Player" if name == "" else f"Player {name}"
    if len(parts) == 0:
        return title
    return f"{title}: {', '.join(parts)}"


# A rider and the horse under it are in the same spot: closer than this the player's horse is the one the player rides
RIDDEN_HORSE_METERS: int = 2


def _describe_riding(character: dict[str, Any]) -> str:
    """'riding' with the name of the horse, if the game mod could tell which horse it is"""
    mount = str(character.get("mount", "")).strip()
    return "riding" if mount == "" else f"riding {mount}"


def _describe_sitting(character: dict[str, Any]) -> str:
    """'sitting on' with the name of the piece of furniture, if the game mod sent one"""
    seat = str(character.get("seat", "")).strip()
    return "sitting" if seat == "" else f"sitting on {seat}"


def _describe_horse(horse: Any, companion: Any) -> str:
    """The line about the horse of the companion, or empty if it has none"""
    if not isinstance(horse, dict):
        return ""
    title = " ".join(text for text in [str(horse.get("name", "")).strip(), str(horse.get("ref_id", ""))] if text != "")
    is_riding = isinstance(companion, dict) and bool(companion.get("riding"))
    if is_riding and horse.get("ride_wanted"):
        where = "you ride it"
    elif "distance_meters" in horse:
        where = _describe_where(horse) + " of you"
        if horse.get("ride_wanted"):
            where += ", you are getting on it"
    else:
        where = "not nearby (mount brings it to you)"
    if horse.get("called"):
        where += ", running to the player"
    lock = ", ride_lock on (you do not mount or dismount with the player)" if horse.get("ride_locked") else ""
    return f"Your horse: {title}, {where}{lock}"


def _describe_player_horse(horse: Any, player: Any) -> str:
    """The line about the horse the player rode last, or empty if the game mod knows none"""
    if not isinstance(horse, dict):
        return ""
    title = " ".join(text for text in [str(horse.get("name", "")).strip(), str(horse.get("ref_id", ""))] if text != "")
    is_riding = isinstance(player, dict) and bool(player.get("riding"))
    distance = horse.get("distance_meters")
    if is_riding and isinstance(distance, int) and distance <= RIDDEN_HORSE_METERS:
        where = "the player rides it"
    elif "distance_meters" in horse:
        where = _describe_where(horse) + " of the player"
        if horse.get("called"):
            where += ", running to the player"
    else:
        where = "not nearby (call_horse brings it to the player)"
    return f"Player's horse: {title}, {where}"


def _describe_companion(companion: Any, nearby: list[dict[str, Any]]) -> str:
    if not isinstance(companion, dict):
        return "You have no body in the game: the player has no follower."
    name = companion.get("name", "unknown")
    if companion.get("dead"):
        return f"You, {name}: dead"

    parts: list[str] = [f"health {companion.get('health_percent')}%"]
    if not companion.get("nearby"):
        place = str(companion.get("place", "")).strip()
        parts.append("far away from the player" if place == "" else f"in {place}, not where the player is")
    elif "distance_meters" in companion:
        parts.append(_describe_where(companion))
        if "facing_degrees" in companion:
            parts.append(f"faces {compass_direction(companion['facing_degrees'])}")
        if "player_angle_degrees" in companion:
            parts.append(f"player {relative_direction(companion['player_angle_degrees'])} of you")
    # A rider follows or waits as well, so that comes behind it
    if companion.get("riding"):
        parts.append(_describe_riding(companion))
    walk_target_ref_id = companion.get("walk_target_ref_id")
    if walk_target_ref_id is not None:
        # In the saddle the same number says what the companion rides to
        way = "riding to" if companion.get("riding") else "walking to"
        parts.append(" ".join(text for text in [way, _name_of(walk_target_ref_id, nearby), walk_target_ref_id] if text != ""))
    elif companion.get("sitting") and not companion.get("riding"):
        parts.append(_describe_sitting(companion))
    elif companion.get("leader_ref_id") is not None:
        leader_ref_id = companion["leader_ref_id"]
        parts.append(" ".join(text for text in ["following", _name_of(leader_ref_id, nearby), leader_ref_id] if text != ""))
    else:
        parts.append("waiting" if companion.get("waiting") else "following")
    if companion.get("running"):
        parts.append("running")
    if companion.get("sneaking"):
        parts.append("sneaking")
    # The command sneak took the companion out of sneaking as the player does
    if companion.get("sneak_mode") in (consts.SNEAK_ON, consts.SNEAK_OFF):
        parts.append(f"sneak {companion['sneak_mode']}")
    # The command passive: the companion starts no fight of its own accord
    if companion.get("passive"):
        parts.append("passive full (you do not fight at all)" if companion.get("no_fight") else "passive on")
    # attack with 'hold': the companion keeps to its spot in a fight until a command sends it somewhere
    # cover: the spot it keeps to is one its enemies could not see when it took it
    if companion.get("in_cover"):
        parts.append("in cover")
    elif companion.get("holding_position"):
        parts.append("holding position")
    if companion.get("leading") == LEAD_WAITING:
        parts.append("leading the player (waiting for the player to catch up)")
    elif companion.get("leading") == LEAD_WALKING:
        parts.append("leading the player")
    # Healing by itself is only told when it is not as usual
    auto_heal_percent = companion.get("auto_heal_percent")
    if auto_heal_percent == 0:
        parts.append("auto-heal off")
    elif auto_heal_percent is not None and auto_heal_percent != consts.AUTO_HEAL_USUAL_PERCENT:
        parts.append(f"auto-heal below {auto_heal_percent}%")
    if companion.get("retreating"):
        parts.append("retreating")
    target_ref_id = companion.get("target_ref_id")
    if target_ref_id is not None:
        # The name is only known if the target is in the list of characters nearby
        parts.append(" ".join(text for text in ["fighting", _name_of(target_ref_id, nearby), target_ref_id] if text != ""))
    elif companion.get("in_combat"):
        parts.append("fighting")
    if companion.get("weapon_drawn"):
        parts.append("weapon drawn")
    elif companion.get("weapon_kept_away"):
        parts.append("weapon kept away (sheathe)")
    if "mood" in companion:
        parts.append(f"mood {companion['mood']}")
    if "expression" in companion:
        parts.append(f"face {companion['expression']}")
    look_target_ref_id = companion.get("look_target_ref_id")
    if look_target_ref_id == PLAYER_REF_ID:
        parts.append("looking at the player")
    elif look_target_ref_id is not None:
        parts.append(" ".join(text for text in ["looking at", _name_of(look_target_ref_id, nearby), look_target_ref_id] if text != ""))
    return f"You, {name}: {', '.join(parts)}"


def _describe_stats(player_stats: Any, companion_stats: Any) -> list[str]:
    """Level, skills and so on of the player and the level of the companion, as far as the game sent them"""
    if not isinstance(player_stats, dict):
        return ["The game did not send the stats. That needs a newer game mod."]
    parts: list[str] = [f"level {player_stats.get('level')}"]
    if player_stats.get("level_up_waiting"):
        parts.append("a level-up is waiting in the skills menu")
    perk_points = player_stats.get("perk_points", 0)
    if perk_points > 0:
        parts.append(f"{perk_points} perk point{'s' if perk_points != 1 else ''} to spend")
    parts.append(f"health {player_stats.get('health')}")
    parts.append(f"magicka {player_stats.get('magicka')} ({player_stats.get('magicka_percent')}%)")
    parts.append(f"stamina {player_stats.get('stamina')} ({player_stats.get('stamina_percent')}%)")
    parts.append(f"carries {player_stats.get('carried')} of {player_stats.get('carry_capacity')}")
    lines: list[str] = ["Player stats: " + ", ".join(parts)]
    skills = sorted(player_stats.get("skills", []), key=lambda skill: -skill.get("level", 0))
    lines.append("Player skills: " + ", ".join(f"{skill.get('name')} {skill.get('level')}" for skill in skills))
    if isinstance(companion_stats, dict):
        lines.append(f"Your stats: level {companion_stats.get('level')}, health {companion_stats.get('health')}, "
                     f"magicka {companion_stats.get('magicka')} ({companion_stats.get('magicka_percent')}%), "
                     f"stamina {companion_stats.get('stamina')} ({companion_stats.get('stamina_percent')}%)")
    return lines


def _describe_found(wanted: str, found_for: Any, found: Any, is_from_companion: bool) -> list[str]:
    """What the game found for the name the AI asked for, one line per match"""
    if not isinstance(found_for, str) or found_for.lower() != wanted.lower():
        return [f"The game could not look for '{wanted}': that needs the newest plugin of the game mod (KI_MCP_Gefaehrte.dll, interface version 10)."]
    if not isinstance(found, list) or len(found) == 0:
        return [f"Found for '{wanted}': nothing with that name in the loaded area. Names are as the game shows them. "
                "Who or what is inside a building is only found from inside: look for the door to that building instead."]
    lines = [f"Found for '{wanted}':"]
    for match in found:
        label = str(match.get("kind"))
        if match.get("dead"):
            label += ", dead"
        lines.append(f"{match.get('ref_id')} {match.get('name')}, {label}, {_describe_position(match, is_from_companion)}")
    return lines


def _describe_space(space: Any, look: Any = None, wanted_direction: str = "", wanted_meters: int = 0) -> str:
    """What rays found around the companion, as one line: walls, rising ground and drops with their direction and
    distance, and the directions that are open.

    Args:
        look: How the rays looked, as the game mod says it ('space_look' of the state). None from a game mod whose
            plugin can only look all around
        wanted_direction: The word of the AI for the direction it wanted to look into, or empty
        wanted_meters: How far the AI wanted to look, 0 = it did not say
    """
    if not isinstance(space, list) or len(space) == 0:
        return ("Space around you: the game could not measure it (your character is not in the loaded area, "
                "or the plugin of the game mod is older than interface version 9).")
    after = ""
    if not isinstance(look, dict):
        start = "Space around you (rays at chest height, about 15 m far): "
        names = [relative_direction(direction.get("angle_degrees", 0)) for direction in space]
        if wanted_direction != "" or wanted_meters > 0:
            after = (" (The plugin of the game mod is older than interface version 13: it cannot look into one direction "
                     "or further than this, so this is the usual look all around.)")
    else:
        meters = look.get("meters", 0)
        facing = compass_direction(look.get("facing_degrees", 0))
        if meters > SPACE_LOADED_METERS:
            after = (f" Outdoors the game only knows the ground and the walls of about {SPACE_LOADED_METERS} m around the player: "
                     "further out 'open' just means that nothing was found.")
        if look.get("angle_degrees", 0) >= 360 and wanted_direction == "":
            start = f"Space around you (rays at chest height, about {meters} m far, you face {facing}): "
            names = [relative_direction(direction.get("angle_degrees", 0)) for direction in space]
        elif look.get("angle_degrees", 0) >= 360:
            start = f"Space around you (rays at chest height, about {meters} m far, by the compass, you face {facing}): "
            names = [compass_direction(direction.get("compass_degrees", 0)) for direction in space]
        else:
            middle = wanted_direction if wanted_direction != "" else compass_direction(look.get("heading_degrees", 0))
            # 'ahead' and the like say nothing about the map, so the point of the compass goes along
            compass = "" if middle in COMPASS_DIRECTIONS else f", that is {compass_direction(look.get('heading_degrees', 0))}"
            start = (f"Space towards {middle}{compass} (rays at chest height, about {meters} m far, "
                     f"fanned out over {look.get('angle_degrees', 0)} degrees): ")
            names = []
            for direction in space:
                offset = direction.get("offset_degrees", 0)
                if offset == 0:
                    names.append(middle)
                else:
                    names.append(f"{abs(offset)} degrees {'left' if offset < 0 else 'right'} of {middle}")
    walls: list[str] = []
    slopes: list[str] = []
    drops: list[str] = []
    open_directions: list[str] = []
    for name, direction in zip(names, space):
        obstacle = direction.get("obstacle")
        if obstacle == SPACE_WALL:
            walls.append(f"{name} {direction.get('obstacle_meters')} m")
        elif obstacle == SPACE_SLOPE:
            slopes.append(f"{name} {direction.get('obstacle_meters')} m")
        if "drop_meters" in direction:
            drops.append(f"{name} {direction['drop_meters']} m")
        elif obstacle not in (SPACE_WALL, SPACE_SLOPE):
            open_directions.append(name)
    parts: list[str] = []
    if len(walls) > 0:
        parts.append("wall " + ", ".join(walls))
    if len(slopes) > 0:
        parts.append("ground rises " + ", ".join(slopes))
    if len(drops) > 0:
        parts.append("DROP " + ", ".join(drops))
    if len(open_directions) > 0:
        parts.append("open " + ", ".join(open_directions))
    return start + "; ".join(parts) + after


def _describe_nearby_character(character: dict[str, Any], is_from_companion: bool = False) -> str:
    line = f"{character.get('ref_id')} {character.get('name')}, "
    if character.get("dead"):
        line += "dead" + _describe_item_count(character) + ", "
    line += _describe_position(character, is_from_companion)
    if character.get("hostile"):
        line += ", hostile"
    # 'visible' from the companion: whom it does not see, but has close by or hears
    if character.get("sense") == SENSE_CLOSE:
        line += ", close"
    elif character.get("sense") == SENSE_HEARD:
        line += ", heard (not seen)"
    return line


def _describe_thing(thing: dict[str, Any], is_from_companion: bool = False) -> str:
    """A piece of furniture, a container or an item that lies around, as a line of the list 'Things'"""
    kind = thing.get("kind")
    if kind == THING_FURNITURE:
        label = "seat" if thing.get("seat") else ("bed" if thing.get("bed") else "furniture")
    elif kind == THING_CONTAINER:
        label = "container, locked" if thing.get("locked") else "container" + _describe_item_count(thing)
    else:
        label = "item"
    return f"{thing.get('ref_id')} {thing.get('name')}, {label}, {_describe_position(thing, is_from_companion)}"


def _describe_item_count(holder: dict[str, Any]) -> str:
    """What a container or a dead character holds, as far as the game told: ', empty' or ', 3 different items'"""
    count = holder.get("item_count")
    if not isinstance(count, int):
        return ""
    if count <= 0:
        return ", empty"
    return ", 1 item" if count == 1 else f", {count} different items"


def _describe_position(character: dict[str, Any], is_from_companion: bool) -> str:
    """Where a character or a thing is: seen from the player and, as far as known, from the companion as well.
    If the game measured from the companion (is_from_companion), there is only that"""
    if is_from_companion:
        return "from you " + _describe_where(character)
    return _describe_where(character) + _describe_from_companion(character)


def _describe_from_companion(character: dict[str, Any]) -> str:
    """The same seen from the companion, as an addition to _describe_where. Empty if that is not known"""
    if "distance_from_companion_meters" not in character:
        return ""
    text = f", from you {character['distance_from_companion_meters']} m"
    if "angle_from_companion_degrees" in character:
        text += f" {relative_direction(character['angle_from_companion_degrees'])}"
    return text


def _describe_where(character: dict[str, Any]) -> str:
    """Distance to whoever the game measured from (the player, unless the AI asked for the view of the companion)
    and, if the game sent it, the direction seen from there"""
    where = f"{character.get('distance_meters')} m"
    angle = character.get("angle_degrees")
    if isinstance(angle, (int, float)) and not isinstance(angle, bool):
        where += f" {relative_direction(angle)}"
    return where + _describe_height(character)


def _describe_height(character: dict[str, Any]) -> str:
    """How much higher or lower than the feet of whoever the game measured from: ', 8 m above' or ', 4 m below'.
    Empty if the game told no height, which it only does from 2 meters on"""
    height = character.get("height_meters")
    if not isinstance(height, int) or isinstance(height, bool) or height == 0:
        return ""
    return f", {abs(height)} m {'above' if height > 0 else 'below'}"


def _name_of(ref_id: str, nearby: list[dict[str, Any]]) -> str:
    for character in nearby:
        if character.get("ref_id") == ref_id:
            return str(character.get("name", ""))
    return ""
