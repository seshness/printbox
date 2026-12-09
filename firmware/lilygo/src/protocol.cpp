#include "protocol.hpp"

namespace printbox {
namespace {

template <class Enum> struct Choice { const char* name; Enum value; };

template <class Enum, size_t N>
bool match(string_view text, const Choice<Enum> (&choices)[N], Enum& value) {
    for (const auto& choice : choices) {
        if (text == choice.name) {
            value = choice.value;
            return true;
        }
    }
    return false;
}

template <class Enum, size_t N>
const char* name(Enum value, const Choice<Enum> (&choices)[N]) {
    for (const auto& choice : choices) {
        if (value == choice.value) return choice.name;
    }
    return "unknown";
}

constexpr Choice<WifiState> kWifi[] = {
    {"unknown", WifiState::Unknown}, {"disconnected", WifiState::Disconnected},
    {"activating", WifiState::Activating}, {"associated", WifiState::Associated},
    {"ip_ready", WifiState::IpReady}
};
constexpr Choice<Internet> kInternet[] = {
    {"unknown", Internet::Unknown}, {"reachable", Internet::Reachable},
    {"degraded", Internet::Degraded}
};
constexpr Choice<TailState> kTail[] = {
    {"unknown", TailState::Unknown}, {"stopped", TailState::Stopped},
    {"needs_authentication", TailState::NeedsAuth}, {"starting", TailState::Starting},
    {"running", TailState::Running}
};
constexpr Choice<PeerState> kPeer[] = {
    {"unknown", PeerState::Unknown}, {"reachable", PeerState::Reachable}
};
constexpr Choice<PrinterState> kPrinter[] = {
    {"unknown", PrinterState::Unknown}, {"idle", PrinterState::Idle},
    {"processing", PrinterState::Processing}, {"stopped", PrinterState::Stopped},
    {"attention", PrinterState::Attention}
};
constexpr Choice<Provisioning> kProvisioning[] = {
    {"closed", Provisioning::Closed}, {"open", Provisioning::Open},
    {"validating", Provisioning::Validating}, {"succeeded", Provisioning::Succeeded},
    {"failed", Provisioning::Failed}
};
constexpr Choice<Security> kSecurity[] = {
    {"wpa2-personal", Security::Wpa2}, {"wpa3-personal", Security::Wpa3},
    {"open", Security::Open}, {"unsupported", Security::Unsupported},
    {"enterprise", Security::Enterprise}
};

bool optionalInt(const Json& json, Json::Index i, int minimum, int maximum, int& value) {
    return json.type(i) == JsonType::Missing ||
           (json.intValue(i, value) && value >= minimum && value <= maximum);
}

}  // namespace

const char* securityName(Security security) { return name(security, kSecurity); }
const char* wifiName(WifiState state) { return name(state, kWifi); }
const char* internetName(Internet state) { return name(state, kInternet); }
bool readSecurity(string_view value, Security& security) { return match(value, kSecurity, security); }

bool validSsid(string_view ssid) {
    return !ssid.empty() && ssid.size() <= 32 && validUtf8(ssid, true);
}

bool validPassword(string_view password, Security security) {
    if (security == Security::Wpa2 && password.size() == 64) {
        for (char c : password) if (hexDigit(c) < 0) return false;
        return true;
    }
    if (security != Security::Wpa2 && security != Security::Wpa3) return false;
    if (password.size() < 8 || password.size() > 63) return false;
    for (unsigned char c : password) if (c < 0x20 || c > 0x7e) return false;
    return true;
}

bool readHello(const Json& json, string_view& boot) {
    const auto root = json.root();
    boot = json.string(json.field(root, "boot_id"));
    const auto software = json.string(json.field(root, "software"));
    if (!json.onlyFields(root, {"v", "type", "role", "boot_id", "software"}) ||
        json.string(json.field(root, "role")) != "host" || !validId(boot) ||
        software.empty() || software.size() > 64) return false;
    for (char c : software) {
        if (!validId({&c, 1}) && c != '.' && c != '+') return false;
    }
    return true;
}

bool readStatus(const Json& json, Status& output) {
    const auto root = json.root();
    const auto wifi = json.field(root, "wifi");
    const auto tailscale = json.field(root, "tailscale");
    const auto printer = json.field(root, "printer");
    Status status;
    uint64_t seq;
    if (!json.onlyFields(root, {"v", "type", "seq", "wifi", "internet", "tailscale",
                                "printer", "provisioning", "setup_hint"}) ||
        !json.onlyFields(wifi, {"state", "ssid", "rssi_dbm", "signal"}) ||
        !json.onlyFields(tailscale, {"state", "peer"}) ||
        !json.onlyFields(printer, {"state", "queue_depth"}) ||
        !json.uintValue(json.field(root, "seq"), seq) || seq > UINT32_MAX ||
        !match(json.string(json.field(wifi, "state")), kWifi, status.wifi) ||
        !match(json.string(json.field(root, "internet")), kInternet, status.internet) ||
        !match(json.string(json.field(tailscale, "state")), kTail, status.tailscale) ||
        !match(json.string(json.field(printer, "state")), kPrinter, status.printer) ||
        !match(json.string(json.field(root, "provisioning")), kProvisioning, status.provisioning)) {
        return false;
    }
    status.seq = static_cast<uint32_t>(seq);
    const auto ssid = json.field(wifi, "ssid");
    if (ssid) {
        const auto value = json.string(ssid);
        if (!validSsid(value)) return false;
        copyText(status.ssid, value);
    }
    const auto peer = json.field(tailscale, "peer");
    if (!match(json.string(peer), kPeer, status.peer)) return false;
    const auto hint = json.field(root, "setup_hint");
    if (hint && !json.boolValue(hint, status.setupHint)) return false;
    const auto rssi = json.field(wifi, "rssi_dbm");
    if (rssi) {
        if (!optionalInt(json, rssi, -127, 0, status.rssi)) return false;
        status.hasRssi = true;
    }
    if (!optionalInt(json, json.field(wifi, "signal"), 0, 100, status.signal) ||
        !optionalInt(json, json.field(printer, "queue_depth"), 0, INT32_MAX, status.queueDepth)) {
        return false;
    }
    output = status;
    return true;
}

bool readScan(const Json& json, Networks& output) {
    const auto array = json.field(json.root(), "networks");
    if (!json.onlyFields(json.root(), {"v", "type", "id", "networks"}) ||
        json.type(array) != JsonType::Array) return false;
    Networks networks;
    size_t rows = 0;
    for (auto i = json.first(array); i < json.end(array); i = json.next(i)) {
        const auto ssid = json.string(json.field(i, "ssid"));
        Security security;
        int signal;
        if (++rows > kMaxNetworks || !json.onlyFields(i, {"ssid", "security", "signal"}) ||
            !validSsid(ssid) || !readSecurity(json.string(json.field(i, "security")), security) ||
            !json.intValue(json.field(i, "signal"), signal) || signal < 0 || signal > 100) return false;
        size_t slot = 0;
        while (slot < networks.count) {
            const auto& entry = networks.entries[slot];
            if (ssid == entry.ssid && security == entry.security) break;
            ++slot;
        }
        if (slot == kMaxNetworks) continue;
        auto& entry = networks.entries[slot];
        if (slot == networks.count) ++networks.count;
        if (signal >= entry.signal) {
            copyText(entry.ssid, ssid);
            entry.security = security;
            entry.signal = signal;
        }
    }
    output = networks;
    return true;
}

bool readResult(const Json& json, Result& output) {
    const auto root = json.root();
    const auto result = json.string(json.field(root, "result"));
    const auto reason = json.field(root, "reason");
    const auto internet = json.field(root, "internet");
    Result parsed;
    if (!json.onlyFields(root, {"v", "type", "id", "result", "internet", "reason"}) ||
        (result != "accepted" && result != "rejected")) return false;
    parsed.accepted = result == "accepted";
    if (internet && !match(json.string(internet), kInternet, parsed.internet)) return false;
    if (reason) {
        const auto code = json.string(reason);
        if (!validId(code)) return false;
        static constexpr Choice<Rejection> reasons[] = {
            {"busy", Rejection::Busy}, {"invalid_credentials", Rejection::Credentials},
            {"timeout", Rejection::Timeout}, {"association_failed", Rejection::Association},
            {"dhcp_failed", Rejection::Dhcp}, {"network_unavailable", Rejection::Host},
            {"rollback_failed", Rejection::Host}
        };
        match(code, reasons, parsed.rejection);
    }
    output = parsed;
    return true;
}

void FrameReader::expire(uint32_t now) {
    if (size_ && elapsed(now, started_, 2000)) {
        erase(frame_, size_);
        size_ = 0;
        discarding_ = true;
    }
}

void FrameReader::reset() {
    erase(frame_, size_);
    size_ = complete_ = 0;
    discarding_ = false;
}

bool FrameReader::push(char byte, uint32_t now) {
    expire(now);
    if (byte == '\n') {
        complete_ = discarding_ ? 0 : size_;
        size_ = 0;
        discarding_ = false;
        return complete_ != 0;
    }
    if (discarding_) return false;
    if (size_ == kMaxFrame) {
        erase(frame_, size_);
        size_ = 0;
        discarding_ = true;
        return false;
    }
    if (size_ == 0) started_ = now;
    frame_[size_++] = byte;
    return false;
}

void Button::begin(bool pressed, uint32_t now) {
    raw_ = stable_ = pressed;
    changed_ = now;
    armed_ = false;
}

ButtonEvent Button::update(bool pressed, uint32_t now, bool setupButton) {
    if (pressed != raw_) {
        raw_ = pressed;
        changed_ = now;
    }
    if (raw_ == stable_ || !elapsed(now, changed_, 30)) return ButtonEvent::None;
    stable_ = raw_;
    if (stable_) {
        armed_ = true;
        pressed_ = changed_;
        return ButtonEvent::Press;
    }
    if (!armed_) return ButtonEvent::None; // Input held during boot.
    armed_ = false;
    const uint32_t duration = changed_ - pressed_;
    if (setupButton && duration >= 10000) return ButtonEvent::LongRelease;
    if (setupButton && duration >= 3000) return ButtonEvent::SetupRelease;
    if (duration < 3000) return ButtonEvent::ShortRelease;
    return ButtonEvent::Release;
}

}  // namespace printbox
