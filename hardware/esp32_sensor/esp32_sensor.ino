#include <WiFi.h>
#include <Firebase_ESP_Client.h>

// Provide the token generation process info.
#include "addons/TokenHelper.h"
// Provide the RTDB payload printing info and other helper functions.
#include "addons/RTDBHelper.h"

// -------------------------------------------------------------------
// 🟩 USER CONFIGURATION
// -------------------------------------------------------------------

// 1. Firebase Credentials
#define FIREBASE_HOST "smart-parking-4d06b-default-rtdb.firebaseio.com"
// Replace with your Firebase Database Secret (from Project Settings -> Service Accounts -> Database Secrets)
// OR use your Web API Key if using Email/Password auth
#define FIREBASE_SECRET "aB7PRLK8E6iXpZBiZpHrQhGr7MA0bf3rCvKOnwUB" 

// 2. Hardware Slot ID
#define SLOT_ID "slot1" 

// 3. Multi-WiFi Credentials (Add up to 4 networks)
const char* wifi_networks[][2] = {
  {"Nahhh", "maluheee"},
  {"Chinrasu", "chinna@69"},
  {"Amitab Mama", "aagash006"},
  {"iQOO Z9x 5G", "pravith1"}
};
const int num_networks = 4;

// 4. Ultrasonic Sensor Pins
#define TRIG_PIN 5
#define ECHO_PIN 18

// 5. Status Definitions (cm)
// > 100 = free
// < 30 = occupied
// 30 - 100 = blocked
#define DIST_FREE_MIN 100
#define DIST_OCCUPIED_MAX 30

// -------------------------------------------------------------------

FirebaseData fbdo;
FirebaseAuth auth;
FirebaseConfig config;

long duration;
float distance_cm;
String currentStatus = "unknown";
String previousStatus = "unknown";

unsigned long lastUpdateMillis = 0;
const unsigned long UPDATE_INTERVAL = 30000; // 30 seconds

// Forward Declarations
void connectToWiFi();
float readDistance();
void updateFirebase(float dist, String status);

void setup() {
  Serial.begin(115200);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);

  connectToWiFi();

  // Initialize Firebase
  config.database_url = FIREBASE_HOST;
  config.signer.tokens.legacy_token = FIREBASE_SECRET;

  Firebase.begin(&config, &auth);
  Firebase.reconnectWiFi(true);
  
  Serial.println("Firebase Initialized.");
}

void loop() {
  // Read Ultrasonic Sensor
  distance_cm = readDistance();
  
  // Determine Status
  if (distance_cm > DIST_FREE_MIN) {
    currentStatus = "free";
  } else if (distance_cm < DIST_OCCUPIED_MAX) {
    currentStatus = "occupied";
  } else {
    currentStatus = "blocked";
  }

  // Check if status changed OR 30 seconds have passed
  bool statusChanged = (currentStatus != previousStatus);
  bool timeElapsed = (millis() - lastUpdateMillis >= UPDATE_INTERVAL);

  if (statusChanged || timeElapsed || previousStatus == "unknown") {
    Serial.printf("Status: %s (%.1f cm) -> Updating Firebase...\n", currentStatus.c_str(), distance_cm);
    updateFirebase(distance_cm, currentStatus);
    
    previousStatus = currentStatus;
    lastUpdateMillis = millis();
  }

  delay(2000); // Read every 2 seconds to save CPU, but only push on change
}

float readDistance() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);
  
  duration = pulseIn(ECHO_PIN, HIGH, 30000); // 30ms timeout (~5 meters max)
  if (duration == 0) return 400.0; // Out of range or error (assumes empty)
  
  return (duration * 0.0343) / 2.0;
}

void connectToWiFi() {
  WiFi.mode(WIFI_STA);
  Serial.println("Scanning and connecting to WiFi...");
  
  for (int i = 0; i < num_networks; i++) {
    const char* ssid = wifi_networks[i][0];
    const char* pass = wifi_networks[i][1];
    
    if (strlen(ssid) == 0) continue; // Skip empty
    
    Serial.printf("Trying Network: %s\n", ssid);
    WiFi.begin(ssid, pass);
    
    int attempts = 0;
    while (WiFi.status() != WL_CONNECTED && attempts < 10) {
      delay(1000);
      Serial.print(".");
      attempts++;
    }
    
    if (WiFi.status() == WL_CONNECTED) {
      Serial.println("\nWiFi Connected!");
      Serial.print("IP Address: ");
      Serial.println(WiFi.localIP());
      return;
    } else {
      Serial.println("\nFailed to connect.");
    }
  }
  
  Serial.println("Could not connect to any defined WiFi network. Restarting...");
  delay(3000);
  ESP.restart();
}

void updateFirebase(float dist, String status) {
  if (WiFi.status() != WL_CONNECTED) {
    connectToWiFi();
  }

  // Create JSON Payload
  FirebaseJson json;
  json.set("distance_cm", dist);
  json.set("status", status);
  json.set("last_updated/.sv", "timestamp"); // Server-side timestamp object

  String path = "/slots/";
  path += SLOT_ID;
  path += "/live";

  if (Firebase.RTDB.setJSON(&fbdo, path.c_str(), &json)) {
    Serial.println("Firebase update successful.");
  } else {
    Serial.print("Firebase update failed: ");
    Serial.println(fbdo.errorReason());
  }
}
