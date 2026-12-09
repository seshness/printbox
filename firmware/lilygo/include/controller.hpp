#pragma once

#include "protocol.hpp"

namespace printbox {

constexpr char kFirmware[] = "1.0.1";
enum class Phase { Closed, Open, Submitting, Succeeded, Failed };
enum class Scan { Idle, Pending, Complete, TimedOut };
enum class Action { Ok, Closed, Stale, Busy, RateLimited, Invalid };

class Controller {
public:
    void begin(string_view bootId);
    void link(bool connected, uint32_t now);
    void receive(char byte, uint32_t now);
    void tick(uint32_t now);
    void open(string_view session, uint32_t now);
    void cancel(uint32_t now);
    Action scan(uint32_t now);
    Action submit(const Credentials& credentials, uint32_t now);

    string_view outgoing() const;
    void sent(size_t count);
    bool fresh(uint32_t now) const;
    bool offline(uint32_t now) const;
    bool canSubmit(uint32_t now) const;
    bool active() const { return phase != Phase::Closed; }

    Status status;
    Phase phase = Phase::Closed;
    Scan scanState = Scan::Idle;
    Networks networks;
    Result result;

private:
    enum class Kind { Hello, Open, Scan, Submit, Close };
    struct Packet {
        char data[512];
        size_t length;
        uint32_t created;
        Kind kind;
    };

    FrameReader frames_;
    Json json_;
    char controllerBoot_[65]{};
    char hostBoot_[65]{};
    char session_[65]{};
    char scanId_[65]{};
    char submitId_[65]{};
    Packet tx_[4]{};
    size_t first_ = 0;
    size_t queued_ = 0;
    size_t sent_ = 0;
    size_t resync_ = 0;
    uint32_t linkEpoch_ = 0;
    uint32_t request_ = 0;
    uint32_t helloAt_ = 0;
    uint32_t statusAt_ = 0;
    uint32_t offlineAt_ = 0;
    uint32_t openedAt_ = 0;
    uint32_t activityAt_ = 0;
    uint32_t scanAt_ = 0;
    uint32_t submittedAt_ = 0;
    uint32_t succeededAt_ = 0;
    bool connected_ = false;
    bool helloSeen_ = false;
    bool helloSent_ = false;
    bool statusSeen_ = false;
    bool offline_ = false;
    bool autoScan_ = false;

    void handle(uint32_t now);
    void close(const char* reason, uint32_t now);
    void forgetSession();
    void dropPacket();
    void dropAll();
    bool enqueue(Kind kind, const char* type, const char* id, uint32_t now,
                 const Credentials* credentials = nullptr, const char* reason = nullptr);
    void makeId(char (&id)[65]);
};

}  // namespace printbox
