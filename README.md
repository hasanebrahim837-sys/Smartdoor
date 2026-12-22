# 🏠 Smart Door Access Control System

An IoT-based smart door access control system using **QR Code**, **Face Recognition**, **Python/FastAPI**, **OpenCV**, **ESP32**, and **Blynk**.

## 📋 System Overview

Instead of a permanently installed camera, users scan a QR code displayed outside the miniature house using their smartphones. The QR code redirects them to a web application where they scan their face. The system verifies their identity, and if authorized, sends an HTTP command to the ESP32 to open the door.

```
┌─────────────┐    QR Code     ┌──────────────┐    HTTP     ┌───────────────┐
│  Smartphone │  ──────────►   │  Python/     │  ────────►  │   ESP32       │
│  (Browser)  │  Face Image    │  FastAPI     │  Unlock/    │   + Servo     │
│             │  ◄──────────   │  Backend     │  Lock       │   + Blynk     │
└─────────────┘    Result      └──────────────┘             └───────────────┘
```

## 📁 Project Structure

```
IoT-UAS/
├── backend/                    # Python FastAPI backend
│   ├── main.py                 # FastAPI app with all API routes
│   ├── config.py               # Configuration from environment variables
│   ├── face_recognition_module.py  # Face detection & matching (OpenCV + face_recognition)
│   ├── esp32_controller.py     # HTTP client for ESP32 communication
│   ├── database.py             # PostgreSQL models & operations (SQLAlchemy)
│   ├── auth.py                 # Admin JWT authentication
│   ├── test_esp32_communication.py  # ESP32 communication test script
│   └── requirements.txt        # Python dependencies
├── frontend/                   # Web interface (served by FastAPI)
│   ├── index.html              # Single-page app (access + admin dashboard)
│   ├── style.css               # Mobile-first responsive styles
│   └── script.js               # Camera access, API calls, UI logic
├── esp32/                      # ESP32 Arduino firmware
│   └── smart_door.ino          # Firmware: Wi-Fi, HTTP server, servo, Blynk
├── database/                   # Database files (PostgreSQL)
├── .env                        # Environment configuration (do not commit)
├── .env.example                # Example configuration template
└── README.md                   # This file
```

## 🔧 Component Communication

| From | To | Protocol | Purpose |
|------|----|----------|---------|
| Smartphone | Python Backend | HTTPS (POST `/api/verify-face`) | Send face image for verification |
| Python Backend | ESP32 | HTTP (POST `/unlock`, `/lock`) | Control door servo motor |
| ESP32 | Blynk Cloud | MQTT/HTTPS | Report door status, receive remote commands |
| Admin Browser | Python Backend | HTTPS (various `/api/*`) | User management, access logs |

**All ESP32 HTTP endpoints require an `X-API-Key` header** matching the shared secret configured in both the ESP32 firmware and the Python `.env` file.

---

## 🚀 Setup Instructions

### 1. ESP32 Firmware

**Requirements:**
- Arduino IDE with ESP32 board support
- Libraries: `ESP32Servo`, `BlynkSimpleEsp32`, `WiFi`, `WebServer`

**Steps:**
1. Open `esp32/smart_door.ino` in Arduino IDE.
2. Install required libraries via Library Manager:
   - **ESP32Servo** by Kevin Harrington
   - **Blynk** by Volodymyr Shymanskyy
3. Update configuration constants at the top of the file:
   ```cpp
   const char* WIFI_SSID     = "YOUR_WIFI_SSID";
   const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
   const char* API_SECRET    = "change-this-to-a-strong-secret-key";
   
   #define BLYNK_TEMPLATE_ID   "YOUR_BLYNK_TEMPLATE_ID"
   #define BLYNK_AUTH_TOKEN    "YOUR_BLYNK_AUTH_TOKEN"
   ```
4. Select your ESP32 board and port in Arduino IDE.
5. Upload the firmware.
6. Open Serial Monitor (115200 baud) to see the assigned IP address.

**Hardware Connections:**
| Component | ESP32 Pin |
|-----------|-----------|
| Servo Signal (Orange) | GPIO 13 |
| Servo VCC (Red) | 5V (external power recommended) |
| Servo GND (Brown) | GND |

### 2. Blynk IoT Setup

1. Create a new device in [Blynk Console](https://blynk.cloud).
2. Use Template Name: `SmartDoor`.
3. Create these Datastreams:
   | Virtual Pin | Name | Type | Values |
   |------------|------|------|--------|
   | V0 | Door Status | Integer | 0 (locked) / 1 (unlocked) |
   | V1 | Remote Open | Integer | 0-1 (button) |
   | V2 | Remote Close | Integer | 0-1 (button) |
   | V3 | Last Event | String | — |
4. Create an Event: `unauthorized_access` (Notification type).
5. Copy your Template ID and Auth Token into the ESP32 firmware.

### 3. PostgreSQL Database

```bash
# Create the database and user
psql -U postgres
CREATE USER smartdoor WITH PASSWORD 'smartdoor';
CREATE DATABASE smartdoor OWNER smartdoor;
\q
```

The tables are created automatically when the backend starts.

### 4. Python Backend

**Requirements:** Python 3.8+

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate    # Linux/Mac
venv\Scripts\activate       # Windows

# Install dependencies
pip install -r requirements.txt
```

> **Note:** The `face-recognition` library requires `dlib`, which needs CMake and a C++ compiler. On Windows, install [Visual Studio Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) with C++ workload. On Ubuntu: `sudo apt install cmake build-essential`.

**Configure:**
1. Copy `.env.example` to `.env` (already done at project root).
2. Update `.env` with your ESP32 IP address and other settings.

**Run:**
```bash
# From the backend directory
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

The API docs are available at `http://localhost:8000/docs`.

### 5. Test ESP32 Communication

**Before implementing the full system**, test that Python can communicate with the ESP32:

```bash
cd backend

# Simulated test (no hardware needed)
python test_esp32_communication.py --simulate

# Real hardware test (ESP32 must be running)
python test_esp32_communication.py
```

---

## 📡 API Endpoints

### Public
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/verify-face` | Verify face image for door access |
| GET | `/api/door-status` | Get current door status from ESP32 |
| POST | `/api/session/create` | Create a QR session token |
| GET | `/` | Serve the access page |

### Admin (requires JWT Bearer token)
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/auth/login` | Admin login → JWT token |
| POST | `/api/register-face` | Register new authorized user |
| GET | `/api/users` | List all registered users |
| DELETE | `/api/users/{id}` | Remove a user |
| GET | `/api/access-logs` | View access history |

### ESP32 (requires `X-API-Key` header)
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/unlock` | Unlock the door (move servo) |
| POST | `/lock` | Lock the door |
| GET | `/status` | Get current door state |
| POST | `/notify-unauthorized` | Trigger Blynk alert |

---

## 🔒 Security Features

- **ESP32 API authentication** via shared `X-API-Key` header
- **Admin JWT authentication** for management endpoints
- **Short-lived QR sessions** (5-minute expiry) to prevent replay attacks
- **Face liveness detection** (basic: image quality, face size, blur detection)
- **No raw face image storage** — only 128-d encodings are stored
- **CORS configuration** (restrict origins in production)
- **Input validation** on all endpoints
- **Access logging** of all attempts (granted and denied)

---

## 🔄 System Workflow

1. **QR Code** displayed outside the door encodes a URL: `https://your-server/static/index.html?session=<token>`
2. User scans QR → opens the access page on their smartphone
3. User taps **Start Face Scan** → browser requests camera permission
4. User taps **Verify My Face** → JavaScript captures a frame and sends it to `/api/verify-face`
5. Backend decodes the image → runs liveness check → encodes the face
6. Backend compares against all registered users in the database
7. **If match found**: Backend sends `POST /unlock` to ESP32 → servo opens door → Blynk updates status
8. **If no match**: Backend sends `POST /notify-unauthorized` to ESP32 → Blynk sends alert
9. Door **auto-relocks** after configurable delay (default 5 seconds)

---

## ⚠️ Important Notes

- The ESP32 and Python backend must be on the **same local Wi-Fi network**
- Use **HTTPS** for the public web app in production (required for camera access on most browsers)
- The face recognition threshold (default 0.6) can be adjusted in `.env` — lower = stricter
- For servo power, use an **external 5V supply** for high-torque servos (not the ESP32's 3.3V pin)
- Blynk free tier has limits on the number of devices and notifications
