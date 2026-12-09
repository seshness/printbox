#include <Arduino.h>
#include <USB.h>
#include <esp32-hal-tinyusb.h>
#include <esp_log.h>

#include "display.hpp"

#include <algorithm>
#include <atomic>

namespace {

using namespace printbox;

constexpr int kSetupPin = 14;
constexpr int kStatusPin = 0;
constexpr uint32_t kSetupErrorTime = 5000;

Controller controller;
Portal portal;
Display display;
Button setupButton;
Button statusButton;
std::atomic<bool> damagedCdc{false};
bool setupWakeOnly = false;
bool statusWakeOnly = false;
bool setupError = false;
uint32_t setupErrorAt = 0;

void cdcEvent(void*, esp_event_base_t, int32_t event, void* data) {
    if (event == ARDUINO_USB_CDC_RX_OVERFLOW_EVENT ||
        event == ARDUINO_USB_CDC_DISCONNECTED_EVENT ||
        (event == ARDUINO_USB_CDC_LINE_STATE_EVENT &&
         !static_cast<arduino_usb_cdc_event_data_t*>(data)->line_state.dtr)) {
        damagedCdc.store(true);
    }
}

void serialInput(uint32_t now) {
    const bool connected = tud_cdc_n_connected(0);
    const bool reset = damagedCdc.exchange(false);
    if (!connected || reset) {
        controller.link(false, now);
        for (size_t i = 0; i < kMaxFrame * 2 && Serial.available() > 0; ++i) Serial.read();
        if (!connected) return;
    }
    controller.link(true, now);
    for (size_t i = 0; i < 512 && Serial.available() > 0; ++i) {
        const int byte = Serial.read();
        if (byte >= 0) controller.receive(static_cast<char>(byte), now);
    }
}

void serialOutput() {
    const auto next = controller.outgoing();
    if (next.empty()) return;
    const int available = Serial.availableForWrite();
    if (available <= 0) return;
    const size_t count = Serial.write(reinterpret_cast<const uint8_t*>(next.data()),
                                      std::min(next.size(), static_cast<size_t>(available)));
    controller.sent(count);
}

void openSetup(uint32_t now) {
    if (!controller.fresh(now) || controller.phase == Phase::Submitting ||
        controller.status.provisioning == Provisioning::Validating) return;
    controller.cancel(now);
    portal.stop();
    if (portal.start(now)) {
        controller.open(portal.session(), millis());
        if (controller.active()) {
            setupError = false;
            display.wake(millis());
            return;
        }
        portal.stop();
    }
    setupError = true;
    setupErrorAt = millis();
}

void buttons(uint32_t now) {
    auto event = setupButton.update(digitalRead(kSetupPin) == LOW, now, true);
    if (event == ButtonEvent::Press) {
        setupWakeOnly = !display.awake();
        display.wake(now);
    } else if (event == ButtonEvent::ShortRelease && !setupWakeOnly) {
        display.cycle(now);
    } else if (event == ButtonEvent::SetupRelease) {
        display.wake(now);
        openSetup(now);
    }
    event = statusButton.update(digitalRead(kStatusPin) == LOW, now, false);
    if (event == ButtonEvent::Press) {
        statusWakeOnly = !display.awake();
        display.wake(now);
    } else if (event == ButtonEvent::ShortRelease && !statusWakeOnly) {
        display.cycle(now);
    }
}

}  // namespace

void setup() {
    esp_log_level_set("*", ESP_LOG_NONE);
    Serial.setDebugOutput(false);
    // Arduino's 1200-baud USB touch enters the ROM loader for firmware uploads.
    Serial.enableReboot(true);
    Serial.setTxTimeoutMs(0);
    Serial.setRxBufferSize(8192);
    Serial.onEvent(cdcEvent);

    char boot[33];
    randomHex(boot, 16);
    controller.begin(boot);
    erase(boot, sizeof(boot));
    portal.begin();

    pinMode(kSetupPin, INPUT_PULLUP);
    pinMode(kStatusPin, INPUT_PULLUP);
    setupButton.begin(digitalRead(kSetupPin) == LOW, millis());
    statusButton.begin(digitalRead(kStatusPin) == LOW, millis());
    display.begin(millis());
}

void loop() {
    const uint32_t now = millis();
    serialInput(now);
    controller.tick(now);
    serialOutput();
    buttons(now);
    const uint32_t updated = millis();
    portal.poll(controller, updated);
    if (setupError && elapsed(updated, setupErrorAt, kSetupErrorTime)) setupError = false;
    display.update(controller, portal, updated, setupError);
    delay(1);
}
