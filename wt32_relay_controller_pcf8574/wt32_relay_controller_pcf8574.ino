/*
 * WT32-ETH01 Multi-Relay Pulse Controller — PCF8574 variant (up to 8 relays)
 *
 * - Relays driven via a PCF8574 I2C GPIO expander (shares the OLED I2C bus).
 *   Uses ZERO extra ESP32 GPIOs beyond the I2C pins.
 * - Each relay: momentary pulse — toggle = 500ms, force = 5s.
 * - Endpoints:
 *     POST /switch/relay{1..8}/toggle
 *     POST /switch/relay{1..8}/force
 *     GET  /   |  /status  |  /diag
 * - Independent busy lock per relay (concurrent pulses allowed).
 * - Ethernet preferred (LAN8720), WiFi fallback (WiFi SSID).
 * - OLED 128x64 SSD1306 on IO2/IO15. Basic Auth: USER / PASSWORD
 *
 * I2C bus (IO2 = SDA, IO15 = SCL):
 *   - OLED       @ 0x3C
 *   - PCF8574    @ 0x20  (PCF8574A would be 0x38 - change PCF_ADDR)
 *
 * PCF8574 -> relay module:
 *   P0..P7 -> relay inputs 1..8
 *   A0/A1/A2 -> GND (address 0x20)
 *   VCC/GND/SDA/SCL as usual
 *
 * RELAY LOGIC: default ACTIVE-LOW (RELAY_ACTIVE_LOW = 1). The PCF8574 sinks
 * current strongly (good for active-low) but sources weakly, so active-low is
 * strongly recommended. On power-up all PCF pins are HIGH = all relays OFF.
 *
 * Flashing note: disconnect OLED (and PCF8574 if it pulls I2C oddly) so the
 * IO2/IO15 strapping pins don't block download mode.
 */

#include <WiFi.h>
#include <ETH.h>
#include <ESPAsyncWebServer.h>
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

#define NUM_RELAYS    8          // 1..8
#define PCF_ADDR      0x20       // PCF8574 = 0x20, PCF8574A = 0x38
#define RELAY_ACTIVE_LOW  1      // 1 = active-low (recommended), 0 = active-high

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
Adafruit_SSD1306 display(OLED_WIDTH, OLED_HEIGHT, &Wire, -1);
bool oledOk = false;
bool pcfOk = false;

enum NetMode { NET_NONE, NET_ETH, NET_WIFI };
volatile NetMode netMode = NET_NONE;
bool ethConnected = false;
bool ethGotIP = false;

SemaphoreHandle_t relayBusy[NUM_RELAYS];
const char* relayLabel[NUM_RELAYS];

// Shadow of the PCF8574 output port. Bit = 1 means pin HIGH.
// Protected by pcfMutex since multiple relay tasks may write concurrently.
volatile uint8_t pcfShadow = 0xFF;     // all HIGH at start
SemaphoreHandle_t pcfMutex;

unsigned long lastEthCheck = 0;

enum Screen { SCREEN_STATUS, SCREEN_DIAG };
Screen currentScreen = SCREEN_STATUS;
unsigned long diagShownAt = 0;
unsigned long lastDiagCycle = 0;
unsigned long lastDiagRefresh = 0;

unsigned long requestCount = 0;
unsigned long bootTimeMs = 0;

String macSuffix = "";

struct PulseArgs { uint8_t idx; uint32_t ms; };

// ---------- PCF8574 ----------
// Write the whole shadow byte out to the expander.
bool pcfWrite(uint8_t value) {
  Wire.beginTransmission(PCF_ADDR);
  Wire.write(value);
  return (Wire.endTransmission() == 0);
}

// Set a single relay on/off using active-low/high logic, thread-safe.
void relaySet(uint8_t idx, bool on) {
  if (idx >= NUM_RELAYS) return;
  bool pinHigh = RELAY_ACTIVE_LOW ? !on : on;  // active-low: ON => pin LOW
  xSemaphoreTake(pcfMutex, portMAX_DELAY);
  if (pinHigh) pcfShadow |=  (1 << idx);
  else         pcfShadow &= ~(1 << idx);
  pcfWrite(pcfShadow);
  xSemaphoreGive(pcfMutex);
}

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
  for (int i = 0; i < NUM_RELAYS; i++) {
    Serial.print("  R"); Serial.print(i + 1); Serial.print(": "); Serial.println(relayLabel[i]);
  }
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

  display.drawFastHLine(0, 18, OLED_WIDTH, SSD1306_WHITE);

  // 8 relays in a compact 4-col x 2-row grid of R#:state-initial
  display.setCursor(0, 22);
  for (int i = 0; i < NUM_RELAYS; i++) {
    char c = relayLabel[i][0];           // 'i'dle / 't'oggle / 'f'orce
    if (c == 'i') c = '-';
    display.print("R"); display.print(i + 1); display.print(c);
    display.print(" ");
    if (i % 4 == 3) display.println();
  }

  int16_t x1, y1; uint16_t w, h;
  display.getTextBounds(macSuffix, 0, 0, &x1, &y1, &w, &h);
  display.setCursor(0, OLED_HEIGHT - h);
  display.print(macSuffix);
  display.print(pcfOk ? "" : " [no PCF]");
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
  Serial.print("PCF: "); Serial.println(pcfOk ? "ok" : "MISSING");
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
  display.print("PCF: "); display.println(pcfOk ? "ok" : "MISSING");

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

void relayPulseTask(void *param) {
  PulseArgs *args = (PulseArgs *)param;
  uint8_t idx = args->idx;
  uint32_t ms = args->ms;
  free(args);

  relayLabel[idx] = (ms >= PULSE_FORCE_MS) ? "force" : "toggle";
  drawCurrentScreen();

  relaySet(idx, true);
  vTaskDelay(pdMS_TO_TICKS(ms));
  relaySet(idx, false);

  relayLabel[idx] = "idle";
  drawCurrentScreen();

  xSemaphoreGive(relayBusy[idx]);
  vTaskDelete(NULL);
}

void pulseRelay(uint8_t idx, uint32_t ms, AsyncWebServerRequest *request) {
  if (idx >= NUM_RELAYS) {
    request->send(404, "application/json", "{\"error\":\"no such relay\"}");
    return;
  }
  if (xSemaphoreTake(relayBusy[idx], 0) != pdTRUE) {
    request->send(409, "application/json",
                  "{\"error\":\"busy\",\"message\":\"relay pulse already in progress\"}");
    return;
  }
  PulseArgs *args = (PulseArgs *)malloc(sizeof(PulseArgs));
  if (!args) {
    xSemaphoreGive(relayBusy[idx]);
    request->send(500, "application/json", "{\"error\":\"alloc_failed\"}");
    return;
  }
  args->idx = idx;
  args->ms = ms;

  char taskName[16];
  snprintf(taskName, sizeof(taskName), "relay%u", idx + 1);

  BaseType_t ok = xTaskCreate(relayPulseTask, taskName, 2048, args, 1, NULL);
  if (ok != pdPASS) {
    free(args);
    xSemaphoreGive(relayBusy[idx]);
    request->send(500, "application/json", "{\"error\":\"task_create_failed\"}");
    return;
  }

  String body = "{\"relay\":" + String(idx + 1)
              + ",\"pulse_ms\":" + String(ms)
              + ",\"status\":\"started\"}";
  request->send(202, "application/json", body);
}

String relaysJson() {
  String s = "[";
  for (uint8_t i = 0; i < NUM_RELAYS; i++) {
    bool busy = (uxSemaphoreGetCount(relayBusy[i]) == 0);
    s += "{\"relay\":" + String(i + 1)
       + ",\"state\":\"" + String(relayLabel[i])
       + "\",\"busy\":" + String(busy ? "true" : "false") + "}";
    if (i < NUM_RELAYS - 1) s += ",";
  }
  s += "]";
  return s;
}

void setupRoutes() {
  for (uint8_t i = 0; i < NUM_RELAYS; i++) {
    String base = "/switch/relay" + String(i + 1);
    server.on((base + "/toggle").c_str(), HTTP_POST,
      [i](AsyncWebServerRequest *request){
        if (!checkAuth(request)) return;
        pulseRelay(i, PULSE_TOGGLE_MS, request);
      });
    server.on((base + "/force").c_str(), HTTP_POST,
      [i](AsyncWebServerRequest *request){
        if (!checkAuth(request)) return;
        pulseRelay(i, PULSE_FORCE_MS, request);
      });
  }

  auto statusHandler = [](AsyncWebServerRequest *request){
    if (!checkAuth(request)) return;
    String body = "{";
    body += "\"hostname\":\"" + macHostname() + "\",";
    body += "\"mode\":\""; body += netModeString(); body += "\",";
    body += "\"ip\":\""; body += currentIP(); body += "\",";
    body += "\"pcf_ok\":" + String(pcfOk ? "true" : "false") + ",";
    body += "\"relays\":" + relaysJson();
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
    body += "\"pcf_ok\":" + String(pcfOk ? "true" : "false") + ",";
    body += "\"pcf_addr\":\"0x" + String(PCF_ADDR, HEX) + "\",";
    body += "\"relays\":" + relaysJson() + ",";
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
  Serial.println("=== WT32-ETH01 PCF8574 Relay Controller boot ===");
  Serial.print("Reset reason: "); Serial.println(resetReasonString());

  pcfMutex = xSemaphoreCreateMutex();

  for (int i = 0; i < NUM_RELAYS; i++) {
    relayLabel[i] = "idle";
    relayBusy[i] = xSemaphoreCreateBinary();
    xSemaphoreGive(relayBusy[i]);
  }

  macSuffix = buildMacSuffix();
  Serial.print("Hostname: "); Serial.println(macHostname());

  Wire.begin(OLED_SDA, OLED_SCL);

  // I2C scan
  Serial.println("[I2C] Scanning...");
  for (uint8_t a = 1; a < 127; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      Serial.print("[I2C] Found 0x"); if (a < 16) Serial.print("0"); Serial.println(a, HEX);
    }
  }

  // Init PCF8574: drive all outputs to "OFF" state.
  // active-low => OFF = pin HIGH => shadow 0xFF. active-high => OFF = pin LOW => 0x00.
  pcfShadow = RELAY_ACTIVE_LOW ? 0xFF : 0x00;
  pcfOk = pcfWrite(pcfShadow);
  Serial.print("[PCF8574] init "); Serial.println(pcfOk ? "OK" : "FAILED");

  // OLED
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
