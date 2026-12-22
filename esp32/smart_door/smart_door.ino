/*
 * Smart Door Access Control System - ESP32 Firmware
 * 
 * This firmware runs on an ESP32 and controls a servo motor for door locking/unlocking.
 * It exposes HTTP endpoints for Python backend communication and integrates with Blynk IoT.
 *
 * Hardware Connections:
 *   - Servo signal wire -> GPIO 13 (configurable below)
 *   - Servo VCC -> 5V (use external power for high-torque servos)
 *   - Servo GND -> GND
 *
 * Communication:
 *   - Receives HTTP POST /unlock and /lock from the Python backend
 *   - All requests require X-API-Key header matching the shared secret
 *   - Reports door status to Blynk IoT platform
 */

#include <WiFi.h>
#include <WebServer.h>
#include <ESP32Servo.h>

// ============================================================
// BLYNK CONFIGURATION - Set your Blynk template info
// ============================================================
#define BLYNK_TEMPLATE_ID   "YOUR_BLYNK_TEMPLATE_ID"
#define BLYNK_TEMPLATE_NAME "SmartDoor"
#define BLYNK_AUTH_TOKEN    "YOUR_BLYNK_AUTH_TOKEN"

// Must be defined before BlynkSimpleEsp32.h
#define BLYNK_PRINT Serial
#include <BlynkSimpleEsp32.h>

// ============================================================
// CONFIGURATION - Modify these values for your setup
// ============================================================

// Wi-Fi credentials
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Shared API secret for authenticating requests from Python backend
const char* API_SECRET = "change-this-to-a-strong-secret-key";

// Servo configuration
const int SERVO_PIN          = 13;     // GPIO pin connected to servo signal
const int SERVO_LOCKED_ANGLE = 0;      // Servo angle for locked position (degrees)
const int SERVO_UNLOCK_ANGLE = 90;     // Servo angle for unlocked position (degrees)

// Auto-relock configuration
const unsigned long AUTO_RELOCK_DELAY_MS = 5000;  // Auto-relock after 5 seconds

// HTTP server port
const int HTTP_PORT = 80;

// Blynk Virtual Pins
#define VPIN_DOOR_STATUS  V0   // Door status display (0=locked, 1=unlocked)
#define VPIN_REMOTE_OPEN  V1   // Remote open button
#define VPIN_REMOTE_CLOSE V2   // Remote close button
#define VPIN_LAST_EVENT   V3   // Last access event text

// ============================================================
// GLOBAL VARIABLES
// ============================================================

Servo doorServo;
WebServer server(HTTP_PORT);

enum DoorState { LOCKED, UNLOCKED };
DoorState currentState = LOCKED;

unsigned long unlockTimestamp = 0;
bool autoRelockPending = false;

BlynkTimer blynkTimer;

// ============================================================
// HELPER FUNCTIONS
// ============================================================

/**
 * Authenticate incoming HTTP request using X-API-Key header.
 * Returns true if the request is authorized.
 */
bool authenticateRequest() {
  if (!server.hasHeader("X-API-Key")) {
    server.send(401, "application/json", "{\"error\": \"Missing API key\"}");
    Serial.println("[AUTH] Request rejected: missing API key");
    return false;
  }
  
  String providedKey = server.header("X-API-Key");
  if (providedKey != API_SECRET) {
    server.send(403, "application/json", "{\"error\": \"Invalid API key\"}");
    Serial.println("[AUTH] Request rejected: invalid API key");
    return false;
  }
  
  return true;
}

/**
 * Unlock the door by moving the servo to the unlock angle.
 * Starts the auto-relock timer.
 */
void unlockDoor(const char* source) {
  doorServo.write(SERVO_UNLOCK_ANGLE);
  currentState = UNLOCKED;
  unlockTimestamp = millis();
  autoRelockPending = true;
  
  Serial.printf("[DOOR] Unlocked by %s\n", source);
  
  // Update Blynk
  Blynk.virtualWrite(VPIN_DOOR_STATUS, 1);
  
  // Send event description
  String eventMsg = "Door opened by: ";
  eventMsg += source;
  Blynk.virtualWrite(VPIN_LAST_EVENT, eventMsg);
}

/**
 * Lock the door by moving the servo to the locked angle.
 */
void lockDoor(const char* source) {
  doorServo.write(SERVO_LOCKED_ANGLE);
  currentState = LOCKED;
  autoRelockPending = false;
  
  Serial.printf("[DOOR] Locked by %s\n", source);
  
  // Update Blynk
  Blynk.virtualWrite(VPIN_DOOR_STATUS, 0);
  
  String eventMsg = "Door locked by: ";
  eventMsg += source;
  Blynk.virtualWrite(VPIN_LAST_EVENT, eventMsg);
}

/**
 * Send unauthorized access notification via Blynk.
 */
void notifyUnauthorizedAccess() {
  Blynk.logEvent("unauthorized_access", "Unauthorized access attempt detected!");
  Serial.println("[SECURITY] Unauthorized access notification sent to Blynk");
}

// ============================================================
// HTTP ENDPOINT HANDLERS
// ============================================================

/**
 * POST /unlock
 * Unlocks the door. Requires valid API key.
 * Optional JSON body: {"source": "face_recognition"}
 */
void handleUnlock() {
  if (!authenticateRequest()) return;
  
  if (currentState == UNLOCKED) {
    server.send(200, "application/json", "{\"status\": \"already_unlocked\", \"door\": \"open\"}");
    Serial.println("[HTTP] /unlock - Door already unlocked");
    return;
  }
  
  // Parse source from request body if available
  String source = "http_api";
  if (server.hasArg("plain")) {
    String body = server.arg("plain");
    // Simple JSON parsing for source field
    int sourceIdx = body.indexOf("\"source\"");
    if (sourceIdx >= 0) {
      int colonIdx = body.indexOf(":", sourceIdx);
      int quoteStart = body.indexOf("\"", colonIdx + 1);
      int quoteEnd = body.indexOf("\"", quoteStart + 1);
      if (quoteStart >= 0 && quoteEnd > quoteStart) {
        source = body.substring(quoteStart + 1, quoteEnd);
      }
    }
  }
  
  unlockDoor(source.c_str());
  
  String response = "{\"status\": \"unlocked\", \"door\": \"open\", \"auto_relock_seconds\": ";
  response += String(AUTO_RELOCK_DELAY_MS / 1000);
  response += "}";
  server.send(200, "application/json", response);
  Serial.println("[HTTP] /unlock - Door unlocked successfully");
}

/**
 * POST /lock
 * Locks the door. Requires valid API key.
 */
void handleLock() {
  if (!authenticateRequest()) return;
  
  if (currentState == LOCKED) {
    server.send(200, "application/json", "{\"status\": \"already_locked\", \"door\": \"closed\"}");
    Serial.println("[HTTP] /lock - Door already locked");
    return;
  }
  
  lockDoor("http_api");
  
  server.send(200, "application/json", "{\"status\": \"locked\", \"door\": \"closed\"}");
  Serial.println("[HTTP] /lock - Door locked successfully");
}

/**
 * GET /status
 * Returns current door status. Requires valid API key.
 */
void handleStatus() {
  if (!authenticateRequest()) return;
  
  String state = (currentState == LOCKED) ? "locked" : "unlocked";
  String door = (currentState == LOCKED) ? "closed" : "open";
  
  String response = "{\"status\": \"" + state + "\", \"door\": \"" + door + "\"}";
  server.send(200, "application/json", response);
}

/**
 * POST /notify-unauthorized
 * Triggers an unauthorized access notification via Blynk.
 * Called by the Python backend when face verification fails.
 */
void handleNotifyUnauthorized() {
  if (!authenticateRequest()) return;
  
  notifyUnauthorizedAccess();
  
  server.send(200, "application/json", "{\"status\": \"notification_sent\"}");
  Serial.println("[HTTP] /notify-unauthorized - Notification sent");
}

/**
 * Handle requests to undefined endpoints.
 */
void handleNotFound() {
  server.send(404, "application/json", "{\"error\": \"Endpoint not found\"}");
}

// ============================================================
// BLYNK HANDLERS
// ============================================================

/**
 * Remote OPEN button handler from Blynk app.
 */
BLYNK_WRITE(VPIN_REMOTE_OPEN) {
  int value = param.asInt();
  if (value == 1 && currentState == LOCKED) {
    unlockDoor("blynk_remote");
    Serial.println("[BLYNK] Remote open command received");
  }
}

/**
 * Remote CLOSE button handler from Blynk app.
 */
BLYNK_WRITE(VPIN_REMOTE_CLOSE) {
  int value = param.asInt();
  if (value == 1 && currentState == UNLOCKED) {
    lockDoor("blynk_remote");
    Serial.println("[BLYNK] Remote close command received");
  }
}

/**
 * Blynk connected callback - sync current state.
 */
BLYNK_CONNECTED() {
  Blynk.syncVirtual(VPIN_REMOTE_OPEN);
  Blynk.syncVirtual(VPIN_REMOTE_CLOSE);
  
  // Report current state
  int stateValue = (currentState == LOCKED) ? 0 : 1;
  Blynk.virtualWrite(VPIN_DOOR_STATUS, stateValue);
  Serial.println("[BLYNK] Connected and synced");
}

// ============================================================
// SETUP
// ============================================================

void setup() {
  Serial.begin(115200);
  Serial.println("\n========================================");
  Serial.println("  Smart Door Access Control System");
  Serial.println("  ESP32 Firmware v1.0");
  Serial.println("========================================\n");
  
  // --- Initialize Servo ---
  doorServo.attach(SERVO_PIN);
  doorServo.write(SERVO_LOCKED_ANGLE);
  currentState = LOCKED;
  Serial.printf("[SERVO] Attached to GPIO %d, locked at %d degrees\n", SERVO_PIN, SERVO_LOCKED_ANGLE);
  
  // --- Connect to Wi-Fi ---
  Serial.printf("[WIFI] Connecting to %s", WIFI_SSID);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  
  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 30) {
    delay(500);
    Serial.print(".");
    attempts++;
  }
  
  if (WiFi.status() == WL_CONNECTED) {
    Serial.println(" Connected!");
    Serial.printf("[WIFI] IP Address: %s\n", WiFi.localIP().toString().c_str());
  } else {
    Serial.println(" FAILED!");
    Serial.println("[WIFI] Could not connect. Restarting in 5 seconds...");
    delay(5000);
    ESP.restart();
  }
  
  // --- Initialize Blynk ---
  Blynk.config(BLYNK_AUTH_TOKEN);
  Blynk.connect();
  Serial.println("[BLYNK] Connecting to Blynk...");
  
  // --- Configure HTTP Server ---
  // Collect headers we need for authentication
  const char* headerKeys[] = {"X-API-Key"};
  server.collectHeaders(headerKeys, 1);
  
  // Register endpoint handlers
  server.on("/unlock", HTTP_POST, handleUnlock);
  server.on("/lock",   HTTP_POST, handleLock);
  server.on("/status", HTTP_GET,  handleStatus);
  server.on("/notify-unauthorized", HTTP_POST, handleNotifyUnauthorized);
  server.onNotFound(handleNotFound);
  
  server.begin();
  Serial.printf("[HTTP] Server started on port %d\n", HTTP_PORT);
  
  // --- Print Summary ---
  Serial.println("\n--- Endpoints ---");
  Serial.printf("  POST http://%s/unlock\n", WiFi.localIP().toString().c_str());
  Serial.printf("  POST http://%s/lock\n",   WiFi.localIP().toString().c_str());
  Serial.printf("  GET  http://%s/status\n",  WiFi.localIP().toString().c_str());
  Serial.printf("  POST http://%s/notify-unauthorized\n", WiFi.localIP().toString().c_str());
  Serial.println("  (All require X-API-Key header)\n");
  Serial.println("[SYSTEM] Ready. Waiting for commands...\n");
}

// ============================================================
// MAIN LOOP
// ============================================================

void loop() {
  // Handle incoming HTTP requests
  server.handleClient();
  
  // Run Blynk
  Blynk.run();
  blynkTimer.run();
  
  // Auto-relock logic
  if (autoRelockPending && currentState == UNLOCKED) {
    if (millis() - unlockTimestamp >= AUTO_RELOCK_DELAY_MS) {
      lockDoor("auto_relock");
      Serial.println("[DOOR] Auto-relocked after timeout");
    }
  }
  
  // Small delay to prevent watchdog issues
  delay(10);
}
