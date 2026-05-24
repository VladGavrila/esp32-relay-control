/*
 * WT32-ETH01 Relay Controller — 2-relay variant
 *
 * Simplification of the 3-relay design: the mutually exclusive mode pair
 * (R2/R3) collapses into a SINGLE SPDT relay using its COM/NO/NC contacts.
 *
 *   Relay 1 (IO4)  - power pulse: toggle (500ms) / force (5s), momentary
 *   Relay 2 (IO14) - mode select (SPDT):
 *                      de-energized -> COM-NC = "bottom" (DEFAULT, power-on/safe)
 *                      energized    -> COM-NO = "top"
 *
 * - "bottom" is guaranteed by hardware on power loss (relay falls back to NC).
 * - Mode is persisted to NVS so it's restored on boot (defaults to bottom).
 * - Ethernet preferred (LAN8720), WiFi fallback (WiFi SSID).
 * - OLED 128x64 SSD1306 on IO2/IO15. Basic Auth: USER / PASSWORD
 * - Endpoints:
 *     POST /switch/power/toggle    (R1 500ms)
 *     POST /switch/power/force     (R1 5s)
 *     POST /switch/mode/bottom     (R2 de-energize -> NC)
 *     POST /switch/mode/top        (R2 energize    -> NO)
 *     GET  /  |  /status  |  /diag
 *
 * Pin map (broken-out pins only):
 *   IO4   - Relay 1 (power pulse)
 *   IO14  - Relay 2 (mode)
 *   IO2   - OLED SDA
 *   IO15  - OLED SCL
 * IO12 is now FREE - one fewer strapping-pin headache.
 */

#include <WiFi.h>
#include <ETH.h>
#include <ESPAsyncWebServer.h>
#include <Preferences.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <esp_system.h>
#include <esp_mac.h>

// ---------- Config ----------
#define WIFI_SSID     "UPDATE"
#define WIFI_PASS     "UPDATE"

#define AUTH_USER     "UPDATE"
#define AUTH_PASS     "UPDATE"

#define RELAY_R1_PIN  4    // power pulse
#define RELAY_R2_PIN  14   // mode select (SPDT)

#define RELAY_ON      HIGH
#define RELAY_OFF     LOW

#define PULSE_TOGGLE_MS  500
#define PULSE_FORCE_MS   5000

#define OLED_SDA      2
#define OLED_SCL      15
#define OLED_WIDTH    128
#define OLED_HEIGHT   64
#define OLED_ADDR     0x3C

#define DIAG_INTERVAL_MS  60000
#define DIAG_DURATION_MS  10000
#define ETH_CHECK_INTERVAL_MS  2000

// ---------- Globals ----------
AsyncWebServer server(80);
Preferences prefs;
Adafruit_SSD1306 display(OLED_WIDTH, OLED_HEIGHT, &Wire, -1);
bool oledOk = false;

enum NetMode { NET_NONE, NET_ETH, NET_WIFI };
volatile NetMode netMode = NET_NONE;
bool ethConnected = false;
bool ethGotIP = false;

// modeTop = false => "bottom" (de-energized, NC, default)
// modeTop = true  => "top"    (energized, NO)
bool modeTop = false;

// R1 pulse busy flag + display label
SemaphoreHandle_t r1Busy;
const char* r1Label = "pulse";

unsigned long lastEthCheck = 0;

enum Screen { SCREEN_STATUS, SCREEN_DIAG };
Screen currentScreen = SCREEN_STATUS;
unsigned long diagShownAt = 0;
unsigned long lastDiagCycle = 0;
unsigned long lastDiagRefresh = 0;

unsigned long requestCount = 0;
unsigned long bootTimeMs = 0;

String macSuffix = "";

// ---------- Helpers ----------
String buildMacSuffix() {
  uint8_t mac[6];
  esp_read_mac(mac, ESP_MAC_ETH);
  char buf[12];
  snprintf(buf, sizeof(buf), "%02x-%02x-%02x", mac[3], mac[4], mac[5]);
  return String(buf);
}
String macHostname() { return "espoc-" + macSuffix; }
String macString() {
  uint8_t mac[6];
  esp_read_mac(mac, ESP_MAC_ETH);
  char buf[24];
  snprintf(buf, sizeof(buf), "%02X:%02X:%02X:%02X:%02X:%02X",
           mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  return String(buf);
}
String uptimeString() {
  unsigned long s = (millis() - bootTimeMs) / 1000;
  unsigned long d = s / 86400; s %= 86400;
  unsigned long h = s / 3600;  s %= 3600;
  unsigned long m = s / 60;    s %= 60;
  char buf[32];
  if (d > 0) snprintf(buf, sizeof(buf), "%lud %luh %lum", d, h, m);
  else if (h > 0) snprintf(buf, sizeof(buf), "%luh %lum %lus", h, m, s);
  else snprintf(buf, sizeof(buf), "%lum %lus", m, s);
  return String(buf);
}
const char* resetReasonString() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON:   return "power-on";
    case ESP_RST_EXT:       return "external";
    case ESP_RST_SW:        return "software";
    case ESP_RST_PANIC:     return "panic";
    case ESP_RST_INT_WDT:   return "int wdt";
    case ESP_RST_TASK_WDT:  return "task wdt";
    case ESP_RST_WDT:       return "other wdt";
    case ESP_RST_DEEPSLEEP: return "deepsleep";
    case ESP_RST_BROWNOUT:  return "brownout";
    default:                return "unknown";
  }
}
const char* netModeString() {
  return netMode == NET_ETH ? "ethernet" : netMode == NET_WIFI ? "wifi" : "none";
}
const char* modeString() { return modeTop ? "top" : "bottom"; }
String currentIP() {
  if (netMode == NET_ETH)  return ETH.localIP().toString();
  if (netMode == NET_WIFI) return WiFi.localIP().toString();
  return "0.0.0.0";
}

// ---------- Display + Serial Mirror ----------
void drawStatusScreen() {
  Serial.println("==== STATUS ====");
  if (netMode == NET_ETH)      { Serial.println("Mode: Ethernet"); Serial.print("IP:   "); Serial.println(ETH.localIP()); }
  else if (netMode == NET_WIFI){ Serial.println("Mode: WiFi");     Serial.print("IP:   "); Serial.println(WiFi.localIP()); }
  else                         { Serial.println("Mode: -");        Serial.println("No connection"); }
  Serial.print("  R1 (power): "); Serial.println(r1Label);
  Serial.print("  R2 (mode):  "); Serial.println(modeString());
  Serial.print("MAC: "); Serial.println(macSuffix);
  Serial.println("================");

  if (!oledOk) return;
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);
  if (netMode == NET_ETH)      { display.println("Mode: Ethernet"); display.print("IP: "); display.println(ETH.localIP()); }
  else if (netMode == NET_WIFI){ display.println("Mode: WiFi");     display.print("IP: "); display.println(WiFi.localIP()); }
  else                         { display.println("Mode: -");        display.println("No connection"); }

  display.drawFastHLine(0, 22, OLED_WIDTH, SSD1306_WHITE);

  display.setCursor(0, 28);
  display.println("Relays:");
  display.print("  R1 (power): "); display.println(r1Label);
  display.print("  R2 (mode):  "); display.println(modeString());

  int16_t x1, y1; uint16_t w, h;
  display.getTextBounds(macSuffix, 0, 0, &x1, &y1, &w, &h);
  display.setCursor(0, OLED_HEIGHT - h);
  display.print(macSuffix);
  display.display();
}

void drawDiagScreen() {
  Serial.println("==== DIAGNOSTICS ====");
  Serial.print("Up: "); Serial.println(uptimeString());
  Serial.print("Heap: "); Serial.print(ESP.getFreeHeap() / 1024); Serial.println(" KB");
  Serial.print("Net: "); Serial.println(netModeString());
  Serial.print("IP: "); Serial.println(currentIP());
  if (netMode == NET_WIFI) { Serial.print("RSSI: "); Serial.print(WiFi.RSSI()); Serial.println(" dBm"); }
  Serial.print("Reqs: "); Serial.println(requestCount);
  Serial.println("=====================");

  if (!oledOk) return;
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);
  display.println("-- Diagnostics --");
  display.print("Up: "); display.println(uptimeString());
  display.print("Heap: "); display.print(ESP.getFreeHeap() / 1024); display.println(" KB");
  display.print("Net: "); display.println(netModeString());
  display.print("IP: "); display.println(currentIP());
  if (netMode == NET_WIFI) { display.print("RSSI: "); display.print(WiFi.RSSI()); display.println(" dBm"); }
  display.print("Reqs: "); display.println(requestCount);

  int16_t x1, y1; uint16_t w, h;
  display.getTextBounds(macSuffix, 0, 0, &x1, &y1, &w, &h);
  display.setCursor(0, OLED_HEIGHT - h);
  display.print(macSuffix);
  display.display();
}

void drawCurrentScreen() {
  if (currentScreen == SCREEN_DIAG) drawDiagScreen();
  else drawStatusScreen();
}

// ---------- Persistence ----------
void loadState() {
  prefs.begin("relays", false);
  if (prefs.isKey("modeTop")) {
    modeTop = prefs.getBool("modeTop", false);
  } else {
    modeTop = false;                  // default: bottom (de-energized)
    prefs.putBool("modeTop", modeTop);
  }
  prefs.end();
  Serial.print("Loaded mode: "); Serial.println(modeString());
}

void saveState() {
  prefs.begin("relays", false);
  prefs.putBool("modeTop", modeTop);
  prefs.end();
}

void applyMode() {
  // top => energize (COM-NO), bottom => de-energize (COM-NC)
  digitalWrite(RELAY_R2_PIN, modeTop ? RELAY_ON : RELAY_OFF);
}

// ---------- Network ----------
void onEvent(arduino_event_id_t event) {
  switch (event) {
    case ARDUINO_EVENT_ETH_START:
      ETH.setHostname(macHostname().c_str());
      break;
    case ARDUINO_EVENT_ETH_CONNECTED:
      Serial.println("[ETH] Link up");
      ethConnected = true;
      break;
    case ARDUINO_EVENT_ETH_GOT_IP:
      Serial.print("[ETH] Got IP: "); Serial.println(ETH.localIP());
      ethGotIP = true;
      netMode = NET_ETH;
      drawCurrentScreen();
      break;
    case ARDUINO_EVENT_ETH_DISCONNECTED:
      Serial.println("[ETH] Disconnected");
      ethConnected = false;
      ethGotIP = false;
      if (netMode == NET_ETH) { netMode = NET_NONE; drawCurrentScreen(); }
      break;
    case ARDUINO_EVENT_ETH_STOP:
      ethConnected = false;
      ethGotIP = false;
      break;
    default: break;
  }
}

bool tryWifi(uint32_t timeoutMs = 15000) {
  Serial.print("[WiFi] Connecting to "); Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(macHostname().c_str());
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - start) < timeoutMs) {
    delay(250); Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("[WiFi] Connected, IP: "); Serial.println(WiFi.localIP());
    netMode = NET_WIFI;
    return true;
  }
  Serial.print("[WiFi] Failed, status="); Serial.println(WiFi.status());
  WiFi.disconnect(true, true);
  WiFi.mode(WIFI_OFF);
  return false;
}

// ---------- API ----------
bool checkAuth(AsyncWebServerRequest *request) {
  if (!request->authenticate(AUTH_USER, AUTH_PASS)) {
    request->requestAuthentication();
    return false;
  }
  requestCount++;
  return true;
}

void r1PulseTask(void *param) {
  uint32_t ms = (uint32_t)(uintptr_t)param;
  r1Label = (ms >= PULSE_FORCE_MS) ? "force" : "toggle";
  drawCurrentScreen();

  digitalWrite(RELAY_R1_PIN, RELAY_ON);
  vTaskDelay(pdMS_TO_TICKS(ms));
  digitalWrite(RELAY_R1_PIN, RELAY_OFF);

  r1Label = "pulse";
  drawCurrentScreen();

  xSemaphoreGive(r1Busy);
  vTaskDelete(NULL);
}

void pulseR1(uint32_t ms, AsyncWebServerRequest *request) {
  if (xSemaphoreTake(r1Busy, 0) != pdTRUE) {
    request->send(409, "application/json",
                  "{\"error\":\"busy\",\"message\":\"R1 pulse already in progress\"}");
    return;
  }
  BaseType_t ok = xTaskCreate(r1PulseTask, "r1pulse", 2048,
                              (void *)(uintptr_t)ms, 1, NULL);
  if (ok != pdPASS) {
    xSemaphoreGive(r1Busy);
    request->send(500, "application/json", "{\"error\":\"task_create_failed\"}");
    return;
  }
  String body = "{\"relay\":\"R1\",\"pulse_ms\":" + String(ms) + ",\"status\":\"started\"}";
  request->send(202, "application/json", body);
}

void setMode(bool top, AsyncWebServerRequest *request) {
  modeTop = top;
  applyMode();
  saveState();
  drawCurrentScreen();
  String body = String("{\"mode\":\"") + modeString() + "\"}";
  request->send(200, "application/json", body);
}

void setupRoutes() {
  server.on("/switch/power/toggle", HTTP_POST, [](AsyncWebServerRequest *request){
    if (!checkAuth(request)) return;
    pulseR1(PULSE_TOGGLE_MS, request);
  });
  server.on("/switch/power/force", HTTP_POST, [](AsyncWebServerRequest *request){
    if (!checkAuth(request)) return;
    pulseR1(PULSE_FORCE_MS, request);
  });
  server.on("/switch/mode/bottom", HTTP_POST, [](AsyncWebServerRequest *request){
    if (!checkAuth(request)) return;
    setMode(false, request);   // de-energize -> NC
  });
  server.on("/switch/mode/top", HTTP_POST, [](AsyncWebServerRequest *request){
    if (!checkAuth(request)) return;
    setMode(true, request);    // energize -> NO
  });

  auto statusHandler = [](AsyncWebServerRequest *request){
    if (!checkAuth(request)) return;
    String body = "{";
    body += "\"hostname\":\"" + macHostname() + "\",";
    body += "\"net\":\""; body += netModeString(); body += "\",";
    body += "\"ip\":\""; body += currentIP(); body += "\",";
    body += "\"mode\":\""; body += modeString(); body += "\"";
    body += "}";
    request->send(200, "application/json", body);
  };
  server.on("/status", HTTP_GET, statusHandler);
  server.on("/", HTTP_GET, statusHandler);

  server.on("/diag", HTTP_GET, [](AsyncWebServerRequest *request){
    if (!checkAuth(request)) return;
    String body = "{";
    body += "\"hostname\":\"" + macHostname() + "\",";
    body += "\"mac\":\"" + macString() + "\",";
    body += "\"uptime_s\":" + String((millis() - bootTimeMs) / 1000) + ",";
    body += "\"uptime\":\"" + uptimeString() + "\",";
    body += "\"free_heap\":" + String(ESP.getFreeHeap()) + ",";
    body += "\"net_mode\":\""; body += netModeString(); body += "\",";
    body += "\"ip\":\""; body += currentIP(); body += "\",";
    if (netMode == NET_WIFI) {
      body += "\"wifi_rssi\":" + String(WiFi.RSSI()) + ",";
      body += "\"wifi_ssid\":\"" + WiFi.SSID() + "\",";
    }
    body += "\"reset_reason\":\""; body += resetReasonString(); body += "\",";
    body += "\"request_count\":" + String(requestCount) + ",";
    body += "\"R1_busy\":" + String(uxSemaphoreGetCount(r1Busy) == 0 ? "true" : "false") + ",";
    body += "\"mode\":\""; body += modeString(); body += "\",";
    body += "\"sdk\":\"" + String(ESP.getSdkVersion()) + "\"";
    body += "}";
    request->send(200, "application/json", body);
  });

  server.onNotFound([](AsyncWebServerRequest *request){
    request->send(404, "application/json", "{\"error\":\"not found\"}");
  });

  server.begin();
  Serial.println("[HTTP] Server started on port 80");
}

// ---------- Setup / Loop ----------
void setup() {
  Serial.begin(115200);
  delay(500);
  bootTimeMs = millis();
  Serial.println();
  Serial.println("=== WT32-ETH01 2-Relay Controller boot ===");
  Serial.print("Reset reason: "); Serial.println(resetReasonString());

  // Relays OFF before configuring as outputs
  digitalWrite(RELAY_R1_PIN, RELAY_OFF);
  digitalWrite(RELAY_R2_PIN, RELAY_OFF);
  pinMode(RELAY_R1_PIN, OUTPUT);
  pinMode(RELAY_R2_PIN, OUTPUT);

  r1Busy = xSemaphoreCreateBinary();
  xSemaphoreGive(r1Busy);

  macSuffix = buildMacSuffix();
  Serial.print("Hostname: "); Serial.println(macHostname());

  Wire.begin(OLED_SDA, OLED_SCL);
  if (display.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR)) {
    oledOk = true;
    Serial.println("[OLED] init OK");
    display.clearDisplay();
    display.setTextSize(1);
    display.setTextColor(SSD1306_WHITE);
    display.setCursor(0, 0);
    display.println("Booting...");
    display.display();
  } else {
    Serial.println("[OLED] init FAILED (continuing)");
  }

  loadState();
  applyMode();

  WiFi.onEvent(onEvent);
  Serial.println("[ETH] Starting...");
  ETH.begin(ETH_PHY_LAN8720, 1, 23, 18, 16, ETH_CLOCK_GPIO0_IN);

  Serial.println("[ETH] Waiting up to 60s for IP...");
  unsigned long start = millis();
  while (!ethGotIP && (millis() - start) < 60000) {
    delay(500);
  }

  if (!ethGotIP) {
    Serial.println("[ETH] No IP, falling back to WiFi");
    if (oledOk) {
      display.clearDisplay();
      display.setCursor(0, 0);
      display.println("No Ethernet");
      display.println("Trying WiFi...");
      display.display();
    }
    if (!tryWifi()) {
      netMode = NET_NONE;
      Serial.println("[NET] No connection available");
    }
  }

  drawCurrentScreen();
  setupRoutes();
  lastDiagCycle = millis();
  Serial.println("=== Boot complete ===");
}

void loop() {
  unsigned long now = millis();

  if (currentScreen == SCREEN_STATUS) {
    if (now - lastDiagCycle >= DIAG_INTERVAL_MS) {
      currentScreen = SCREEN_DIAG;
      diagShownAt = now;
      lastDiagRefresh = now;
      drawDiagScreen();
    }
  } else {
    if (now - diagShownAt >= DIAG_DURATION_MS) {
      currentScreen = SCREEN_STATUS;
      lastDiagCycle = now;
      drawStatusScreen();
    } else if (now - lastDiagRefresh >= 1000) {
      lastDiagRefresh = now;
      drawDiagScreen();
    }
  }

  if (now - lastEthCheck > ETH_CHECK_INTERVAL_MS) {
    lastEthCheck = now;
    if (netMode == NET_ETH && !ethGotIP) {
      netMode = NET_NONE;
      drawCurrentScreen();
    }
  }
  delay(20);
}
