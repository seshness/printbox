#pragma once

#include "json.hpp"

namespace printbox {

constexpr size_t kMaxFrame = 4096;
constexpr uint32_t kHeartbeat = 15000;
constexpr uint32_t kHelloInterval = 2000;
constexpr uint32_t kOfflineGrace = 300000;
constexpr uint32_t kIdleTime = 300000;
constexpr uint32_t kSessionTime = 900000;
constexpr uint32_t kScanTime = 25000;
constexpr uint32_t kCandidateTime = 125000;
constexpr uint32_t kSuccessTime = 10000;
constexpr size_t kMaxNetworks = 24;

enum class WifiState { Unknown, Disconnected, Activating, Associated, IpReady };
enum class Internet { Unknown, Reachable, Degraded };
enum class TailState { Unknown, Stopped, NeedsAuth, Starting, Running };
enum class PeerState { Unknown, Reachable };
enum class PrinterState { Unknown, Idle, Processing, Stopped, Attention };
enum class Provisioning { Closed, Open, Validating, Succeeded, Failed };
enum class Security { Wpa2, Wpa3, Open, Unsupported, Enterprise };

struct Status {
    WifiState wifi = WifiState::Unknown;
    Internet internet = Internet::Unknown;
    TailState tailscale = TailState::Unknown;
    PeerState peer = PeerState::Unknown;
    PrinterState printer = PrinterState::Unknown;
    Provisioning provisioning = Provisioning::Closed;
    char ssid[33]{};
    uint32_t seq = 0;
    int rssi = 0;
    int signal = -1;
    int queueDepth = -1;
    bool hasRssi = false;
    bool setupHint = false;
};

struct Network {
    char ssid[33]{};
    Security security = Security::Unsupported;
    int signal = -1;
};

struct Networks {
    Network entries[kMaxNetworks]{};
    size_t count = 0;
};

enum class Rejection { Connection, Busy, Credentials, Timeout, Association, Dhcp, Host };

struct Result {
    bool accepted = false;
    Rejection rejection = Rejection::Connection;
    Internet internet = Internet::Unknown;
};

struct Credentials {
    char ssid[33]{};
    char password[65]{};
    Security security = Security::Wpa2;
    bool hidden = false;

    ~Credentials() { erase(password, sizeof(password)); }
};

const char* securityName(Security security);
const char* wifiName(WifiState state);
const char* internetName(Internet state);
bool readSecurity(string_view value, Security& security);
bool validSsid(string_view ssid);
bool validPassword(string_view password, Security security);
bool readHello(const Json& json, string_view& boot);
bool readStatus(const Json& json, Status& output);
bool readScan(const Json& json, Networks& output);
bool readResult(const Json& json, Result& output);

class FrameReader {
public:
    void expire(uint32_t now);
    void reset();
    // The completed frame is valid until the next byte is fed.
    bool push(char byte, uint32_t now);
    char* data() { return frame_; }
    size_t size() const { return complete_; }

private:
    char frame_[kMaxFrame]{};
    size_t size_ = 0;
    size_t complete_ = 0;
    uint32_t started_ = 0;
    bool discarding_ = false;
};

enum class ButtonEvent { None, Press, ShortRelease, SetupRelease, LongRelease, Release };

class Button {
public:
    void begin(bool pressed, uint32_t now);
    ButtonEvent update(bool pressed, uint32_t now, bool setupButton);

private:
    bool raw_ = false;
    bool stable_ = false;
    bool armed_ = false;
    uint32_t changed_ = 0;
    uint32_t pressed_ = 0;
};

}  // namespace printbox
