"""
The game on the ESP32 display (pi_hub/esp32-display) over MQTT.

The display listens on the pi_hub broker, topic `dart/display`, for the whole
screen as JSON: {"players": [{"name", "score"}], "turn", "darts", "message"}
(see pi_hub/esp32-display/README.md). `display_state()` builds that from the
scoreboard's game state; `Display` publishes it, retained so the display shows
the game as soon as it (re)connects, and only when it changed.

Needs paho-mqtt 2.x (`sudo apt install python3-paho-mqtt`); without it the
display is simply not updated.
"""

import json
import logging
import threading

DEFAULT_HOST = "192.168.1.26"
DEFAULT_PORT = 1883
TOPIC = "dart/display"
MAX_PLAYERS = 6   # the display shows at most this many

log = logging.getLogger(__name__)


def _score(game: str, view: dict):
    """What the display shows next to a player's name (its fonts are ASCII only)."""
    if view.get("out"):
        return "ute"
    big = view["big"]
    if game == "killer":
        return f"{big} x{view.get('caption', '').count('♥')}"
    if big == "✓":
        return "klar"
    return big


def display_state(state: dict) -> dict:
    """The display's game state from the scoreboard's `Game.to_dict()`."""
    players = [{"name": p["name"], "score": _score(state["game"], p)}
               for p in state["players"][:MAX_PLAYERS]]
    shown = {"players": players}
    if state["winners"]:
        names = " och ".join(state["players"][i]["name"] for i in state["winners"])
        shown["turn"] = -1
        shown["message"] = f"{names} vinner!"
        return shown
    # Like the scoreboard: the next player is highlighted as soon as a turn is
    # over, while the finished turn's darts stay on screen until the next throw.
    turn = state.get("up_next", state["current"])
    shown["turn"] = turn if turn < MAX_PLAYERS else -1
    if state["message"]:
        shown["message"] = state["message"]
    elif state["turn"]:
        shown["darts"] = [d["label"] for d in state["turn"]]
    return shown


class Display:
    """Publishes the game to the display; does nothing if paho-mqtt is missing."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                 client_id: str = "dart-scoreboard"):
        self._last = None
        self._lock = threading.Lock()
        self._client = None
        try:
            import paho.mqtt.client as mqtt  # pylint: disable=import-outside-toplevel
        except ImportError:
            log.warning("paho-mqtt saknas (sudo apt install python3-paho-mqtt), "
                        "displayen uppdateras inte")
            return
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        self._client.on_connect = self._on_connect
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._client.connect_async(host, port, keepalive=30)
        self._client.loop_start()
        log.info("Publicerar spelet till displayen via MQTT %s:%d, %s", host, port, TOPIC)

    def update(self, state: dict) -> None:
        """Publish the game unless the display already shows exactly this."""
        if self._client is None:
            return
        payload = json.dumps(display_state(state), ensure_ascii=False)
        with self._lock:
            if payload == self._last:
                return
            self._last = payload
        # Queued by paho while disconnected and sent on reconnect
        self._client.publish(TOPIC, payload, qos=1, retain=True)

    def close(self) -> None:
        if self._client is not None:
            self._client.disconnect()
            self._client.loop_stop()

    @staticmethod
    def _on_connect(client, userdata, flags, reason_code, properties):  # pylint: disable=unused-argument
        if reason_code.is_failure:
            log.warning("MQTT-anslutningen misslyckades: %s", reason_code)
        else:
            log.info("Ansluten till MQTT-brokern")
