from flask import Flask, jsonify, request
import threading
import time

try:
    import serial
    import serial.tools.list_ports
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False
    print("[Warning] pyserial not installed. Serial communication disabled.")
    print("[Warning] Install it with: pip install pyserial")

app = Flask(__name__)

# --- Serial Configuration ---
BAUD_RATE = 9600
serial_port = None
serial_lock = threading.Lock()

# --- Cached sensor data ---
sensor_data = {
    "temperature": None,
    "motion": False
}


def find_arduino_port():
    """Auto-detect the Arduino/ESP32 serial port."""
    if not SERIAL_AVAILABLE:
        return None
    ports = serial.tools.list_ports.comports()
    for port in ports:
        if "Arduino" in port.description or "CH340" in port.description or "USB Serial" in port.description:
            return port.device
    return None


def connect_serial():
    """Attempt to open a serial connection to the Arduino."""
    global serial_port
    if not SERIAL_AVAILABLE:
        print("[Serial] pyserial not available. Skipping hardware connection.")
        return
    port = find_arduino_port()
    if port:
        try:
            serial_port = serial.Serial(port, BAUD_RATE, timeout=2)
            print(f"[Serial] Connected to Arduino on {port}")
        except serial.SerialException as e:
            print(f"[Serial] Failed to connect: {e}")
            serial_port = None
    else:
        print("[Serial] Arduino not found. Running without hardware.")


def send_command(command: str) -> str:
    """Send a command string to the Arduino and return its response."""
    global serial_port
    if serial_port is None or not serial_port.is_open:
        return "error: no serial connection"
    with serial_lock:
        try:
            serial_port.write((command + "\n").encode("utf-8"))
            time.sleep(0.1)
            response = serial_port.readline().decode("utf-8").strip()
            return response if response else "ok"
        except serial.SerialException as e:
            return f"error: {e}"


def poll_sensors():
    """Background thread: continuously poll Arduino for sensor readings."""
    while True:
        if serial_port and serial_port.is_open:
            raw = send_command("READ_SENSORS")
            # Expected format from Arduino: "TEMP:23.5,MOTION:1"
            try:
                parts = dict(item.split(":") for item in raw.split(","))
                sensor_data["temperature"] = float(parts.get("TEMP", sensor_data["temperature"] or 0))
                sensor_data["motion"] = parts.get("MOTION", "0") == "1"
            except (ValueError, AttributeError):
                pass
        time.sleep(5)


# --- API Endpoints ---

@app.route("/", methods=["GET"])
def index():
    """Root endpoint — confirms the service is online."""
    return jsonify({
        "service": "Arduino Home Assistant - Python Backend",
        "status": "online",
        "endpoints": [
            "POST /api/light/on",
            "POST /api/light/off",
            "POST /api/buzzer/on",
            "POST /api/buzzer/off",
            "GET  /api/temperature",
            "GET  /api/motion",
            "GET  /api/status"
        ]
    })


@app.route("/api/light/on", methods=["POST"])
def light_on():
    """Turn the light / LED on."""
    result = send_command("LIGHT_ON")
    return jsonify({"status": "light on", "arduino_response": result})


@app.route("/api/light/off", methods=["POST"])
def light_off():
    """Turn the light / LED off."""
    result = send_command("LIGHT_OFF")
    return jsonify({"status": "light off", "arduino_response": result})


@app.route("/api/buzzer/on", methods=["POST"])
def buzzer_on():
    """Activate the buzzer."""
    result = send_command("BUZZER_ON")
    return jsonify({"status": "buzzer on", "arduino_response": result})


@app.route("/api/buzzer/off", methods=["POST"])
def buzzer_off():
    """Deactivate the buzzer."""
    result = send_command("BUZZER_OFF")
    return jsonify({"status": "buzzer off", "arduino_response": result})


@app.route("/api/temperature", methods=["GET"])
def get_temperature():
    """Return the latest cached temperature reading."""
    return jsonify({"temperature": sensor_data["temperature"], "unit": "C"})


@app.route("/api/motion", methods=["GET"])
def get_motion():
    """Return the latest motion sensor state."""
    return jsonify({"motion_detected": sensor_data["motion"]})


@app.route("/api/status", methods=["GET"])
def get_status():
    """Return full sensor snapshot and connection status."""
    return jsonify({
        "connected": serial_port is not None and serial_port.is_open,
        "sensors": sensor_data
    })


# --- Startup ---

if __name__ == "__main__":
    connect_serial()

    # Start background sensor polling in a daemon thread
    sensor_thread = threading.Thread(target=poll_sensors, daemon=True)
    sensor_thread.start()

    # Run Flask on port 5000, accessible from Node.js on the same machine
    app.run(host="0.0.0.0", port=5000, debug=False)
