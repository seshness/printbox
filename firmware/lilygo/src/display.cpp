#include "display.hpp"

#include <algorithm>
#include <cstdio>

namespace printbox {
namespace {

constexpr uint8_t kDisplayPower = 15;
constexpr uint32_t kScreenTimeout = 30000;
constexpr uint16_t kBackground = 0x0863;
constexpr uint16_t kMuted = 0xbdf7;
constexpr uint16_t kGood = 0x67f0;
constexpr uint16_t kWarning = 0xff2a;
constexpr uint16_t kInfo = 0x8e9f;

const char* printerLabel(PrinterState state) {
    switch (state) {
        case PrinterState::Idle: return "ready";
        case PrinterState::Processing: return "printing";
        case PrinterState::Stopped: return "stopped";
        case PrinterState::Attention: return "needs attention";
        default: return "checking";
    }
}

const char* tailscaleLabel(TailState state) {
    switch (state) {
        case TailState::Running: return "running";
        case TailState::Starting: return "starting";
        case TailState::Stopped: return "stopped";
        case TailState::NeedsAuth: return "sign-in needed";
        default: return "checking";
    }
}

const char* wifiLabel(WifiState state) {
    switch (state) {
        case WifiState::IpReady: return "connected";
        case WifiState::Associated: return "waiting for IP";
        case WifiState::Activating: return "connecting";
        case WifiState::Disconnected: return "offline";
        default: return "checking";
    }
}

void lcdSsid(char (&out)[33], const char* ssid) {
    size_t n = 0;
    for (const auto* p = reinterpret_cast<const unsigned char*>(ssid); *p; ++p) {
        if (*p < 0x80) out[n++] = *p;
        else if ((*p & 0xc0) != 0x80) out[n++] = '?';
    }
    out[n] = 0;
}

void line(TFT_eSPI& screen, char (&text)[61], int x, int y, int font, uint16_t color) {
    if (!text[0]) return;
    if (screen.textWidth(text, font) > 306 - x) {
        size_t end = std::min(strlen(text), sizeof(text) - 3);
        while (end > 0) {
            --end;
            memcpy(text + end, "...", 4);
            if (screen.textWidth(text, font) <= 306 - x) break;
        }
    }
    screen.setTextColor(color, kBackground);
    screen.drawString(text, x, y, font);
}

}  // namespace

bool Display::View::equals(const View& other) const {
    return accent == other.accent && icon == other.icon && setup == other.setup &&
           memcmp(lines, other.lines, sizeof(lines)) == 0;
}

void Display::begin(uint32_t now) {
    pinMode(kDisplayPower, OUTPUT);
    digitalWrite(kDisplayPower, HIGH);
    pinMode(TFT_BL, OUTPUT);
    digitalWrite(TFT_BL, LOW);
    lcd_.init();
    lcd_.setRotation(1);
    lcd_.fillScreen(kBackground);
    sprite_.setColorDepth(8);
    buffered_ = sprite_.createSprite(320, 170) != nullptr;
    bootAt_ = now;
    wake(now);
}

void Display::wake(uint32_t now) {
    lastInput_ = now;
    if (!awake_) dirty_ = true;
    awake_ = true;
}

void Display::cycle(uint32_t now) {
    wake(now);
    details_ = !details_;
}

void Display::update(const Controller& controller, const Portal& portal, uint32_t now,
                     bool setupError) {
    if (awake_ && elapsed(now, lastInput_, kScreenTimeout)) {
        digitalWrite(TFT_BL, LOW);
        awake_ = false;
    }
    // Remove the previous session key from the LCD and sprite even in the dark.
    if (!awake_ && !(previous_.setup && !portal.running())) return;
    View next = view(controller, portal, now, setupError);
    if (!dirty_ && next.equals(previous_)) return;
    previous_ = next;
    paint(next);
    if (dirty_ && awake_) digitalWrite(TFT_BL, HIGH);
    dirty_ = false;
}

Display::View Display::view(const Controller& c, const Portal& portal, uint32_t now,
                            bool setupError) const {
    View v;
    auto& l = v.lines;
    v.accent = kWarning;
    v.icon = '!';
    copyText(l[5], "Hold SETUP to change Wi-Fi");
    if (!c.fresh(now) && !elapsed(now, bootAt_, kHeartbeat)) {
        v.accent = kInfo;
        v.icon = 'i';
        copyText(l[0], "CONNECTING TO");
        copyText(l[1], "COMPUTER");
        copyText(l[2], "Waiting for the computer to start.");
        l[5][0] = 0;
    } else if (!c.fresh(now)) {
        copyText(l[0], "COMPUTER NOT");
        copyText(l[1], "RESPONDING");
        copyText(l[2], "Check the computer's power.");
        copyText(l[3], "If needed, restart the computer.");
        copyText(l[5], c.active() ? "Wi-Fi setup paused" : "Check the USB cable");
    } else if (setupError) {
        copyText(l[0], "SETUP UNAVAILABLE");
        copyText(l[2], "Hold SETUP again to retry.");
    } else if (c.phase == Phase::Submitting) {
        v.accent = kInfo;
        v.icon = 'i';
        copyText(l[0], "CHECKING WI-FI");
        copyText(l[2], "Please wait.");
        copyText(l[3], "Leave the computer plugged in.");
        copyText(l[5], "Follow progress on your phone");
    } else if (c.phase == Phase::Succeeded) {
        v.accent = kGood;
        v.icon = '+';
        copyText(l[0], "WI-FI SAVED");
        copyText(l[2], c.result.internet == Internet::Degraded ? "Internet access is limited."
                     : "The computer joined Wi-Fi.");
        copyText(l[5], "Setup will close shortly");
    } else if (c.phase == Phase::Failed) {
        copyText(l[0], "COULD NOT");
        copyText(l[1], "CONNECT");
        copyText(l[2], c.result.rejection == Rejection::Dhcp ? "The router did not give an IP address."
                     : "Check the Wi-Fi name and password.");
        copyText(l[3], "Try again on your phone.");
        copyText(l[5], "Hold SETUP for a fresh setup session");
    } else if (c.active() && portal.running()) {
        v.accent = kInfo;
        v.icon = 'i';
        v.setup = true;
        copyText(l[0], "WI-FI SETUP");
        copyText(l[1], "Join this network on your phone");
        copyText(l[2], portal.ssid());
        snprintf(l[3], sizeof(l[3]), "Key  %s", portal.password());
        copyText(l[4], kPortalOrigin);
        copyText(l[5], "Stay connected if asked");
    } else {
        const auto& s = c.status;
        if (s.wifi == WifiState::Associated) {
            v.accent = kInfo;
            v.icon = 'i';
            copyText(l[0], "WAITING FOR IP");
            copyText(l[3], "Wi-Fi joined. Checking the router.");
        } else if (c.offline(now)) {
            copyText(l[0], "WI-FI OFFLINE");
            copyText(l[3], "The computer is still retrying.");
            copyText(l[5], "Hold SETUP for 3 seconds, then release");
        } else if (s.wifi != WifiState::IpReady) {
            v.accent = kInfo;
            v.icon = 'i';
            copyText(l[0], "RECONNECTING");
            copyText(l[3], "Trying saved Wi-Fi. Please wait.");
        } else if (s.internet == Internet::Degraded) {
            copyText(l[0], "INTERNET LIMITED");
        } else if (s.tailscale != TailState::Running) {
            copyText(l[0], "CHECK TAILSCALE");
        } else if (s.printer == PrinterState::Attention || s.printer == PrinterState::Stopped) {
            copyText(l[0], "CHECK PRINTER");
        } else if (s.printer == PrinterState::Unknown) {
            v.accent = kInfo;
            v.icon = 'i';
            copyText(l[0], "CHECKING PRINTER");
        } else {
            v.accent = kGood;
            v.icon = '+';
            copyText(l[0], s.printer == PrinterState::Processing ? "PRINTING" : "READY TO PRINT");
        }
        char ssid[33];
        lcdSsid(ssid, s.ssid);
        snprintf(l[2], sizeof(l[2]), "Wi-Fi: %s", ssid[0] ? ssid : wifiLabel(s.wifi));
        if (s.wifi == WifiState::IpReady) {
            snprintf(l[3], sizeof(l[3]), "Tailscale: %s", tailscaleLabel(s.tailscale));
            snprintf(l[4], sizeof(l[4]), "Printer: %s", printerLabel(s.printer));
        }
        if (details_) {
            if (s.internet != Internet::Unknown) {
                const char* connection = s.internet == Internet::Reachable ? "reachable" : "limited";
                const char* peer = s.peer == PeerState::Reachable ? "   Peer: reachable" : "";
                snprintf(l[3], sizeof(l[3]), "Internet: %s%s", connection, peer);
            } else if (s.peer == PeerState::Reachable) {
                copyText(l[3], "Peer: reachable");
            }
            if (s.signal >= 0) {
                snprintf(l[4], sizeof(l[4]), "Signal: %d%%   Printer: %s", s.signal, printerLabel(s.printer));
            } else if (s.hasRssi) {
                snprintf(l[4], sizeof(l[4]), "Signal: %d dBm   Printer: %s", s.rssi, printerLabel(s.printer));
            } else if (s.queueDepth >= 0) {
                snprintf(l[4], sizeof(l[4]), "Jobs: %d   Printer: %s", s.queueDepth, printerLabel(s.printer));
            }
        }
    }
    return v;
}

void Display::paint(View& v) {
    TFT_eSPI& screen = buffered_ ? static_cast<TFT_eSPI&>(sprite_) : lcd_;
    screen.fillRect(0, 0, 320, 170, kBackground);
    screen.setTextDatum(TL_DATUM);
    screen.fillRect(14, 13, 20, 23, v.accent);
    screen.setTextColor(kBackground, v.accent);
    const char icon[] = {v.icon, 0};
    if (v.icon == '+') {
        screen.drawLine(18, 24, 22, 29, kBackground);
        screen.drawLine(22, 29, 30, 19, kBackground);
    } else screen.drawString(icon, 20, 15, 2);
    line(screen, v.lines[0], 43, 10, 4, TFT_WHITE);
    if (v.setup) {
        line(screen, v.lines[1], 14, 39, 2, kMuted);
        line(screen, v.lines[2], 14, 55, 4, TFT_WHITE);
        // Wide keys must stay readable in full, including those with many W or M glyphs.
        const bool wideKey = screen.textWidth(v.lines[3], 4) > 292;
        line(screen, v.lines[3], 14, wideKey ? 89 : 83, wideKey ? 2 : 4, TFT_WHITE);
        line(screen, v.lines[4], 14, 111, 4, v.accent);
    } else {
        line(screen, v.lines[1], 43, 37, 4, TFT_WHITE);
        int y = v.lines[1][0] ? 72 : 58;
        for (int i = 2; i < 5; ++i, y += 20) {
            line(screen, v.lines[i], 14, y, 2, TFT_WHITE);
        }
    }
    screen.drawFastHLine(14, 142, 292, v.accent);
    line(screen, v.lines[5], 14, 148, 2, kMuted);
    if (buffered_) sprite_.pushSprite(0, 0);
}

}  // namespace printbox
