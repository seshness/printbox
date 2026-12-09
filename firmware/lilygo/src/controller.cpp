#include "controller.hpp"

#include <cstdio>

namespace printbox {
namespace {

// A partial frame is invalidated before resuming at the next LF.
constexpr string_view kResync = "!\n";

void field(Writer& writer, string_view key, string_view value) {
    writer.add(",");
    writer.quoted(key);
    writer.add(":");
    writer.quoted(value);
}

}  // namespace

void Controller::begin(string_view bootId) {
    copyText(controllerBoot_, bootId);
}

void Controller::link(bool connected, uint32_t now) {
    if (connected == connected_) return;
    connected_ = connected;
    // An RX overflow can invalidate this link without closing the Linux TTY.
    // A new controller handshake ID also resets the host-side authorization.
    if (!connected_) ++linkEpoch_;
    frames_.reset();
    dropAll();
    forgetSession();
    helloSent_ = helloSeen_ = statusSeen_ = offline_ = false;
    status = {};
    helloAt_ = now - kHelloInterval;
}

bool Controller::fresh(uint32_t now) const {
    return connected_ && helloSeen_ && statusSeen_ && !elapsed(now, statusAt_, kHeartbeat);
}

bool Controller::offline(uint32_t now) const {
    return fresh(now) && offline_ && (status.setupHint || elapsed(now, offlineAt_, kOfflineGrace));
}

void Controller::receive(char byte, uint32_t now) {
    if (!connected_ || !frames_.push(byte, now)) return;
    if (json_.parse(frames_.data(), frames_.size())) handle(now);
    erase(frames_.data(), frames_.size());
}

void Controller::handle(uint32_t now) {
    const auto root = json_.root();
    uint64_t version;
    if (!json_.uintValue(json_.field(root, "v"), version) || version != 1) return;
    const auto type = json_.string(json_.field(root, "type"));
    if (type == "hello") {
        string_view boot;
        if (!helloSent_ || !readHello(json_, boot)) return;
        if (hostBoot_[0] && boot != hostBoot_) {
            dropAll();
            forgetSession();
            statusSeen_ = offline_ = false;
            status = {};
        }
        copyText(hostBoot_, boot);
        helloSeen_ = true;
        return;
    }
    if (!helloSeen_) return;
    if (type == "status") {
        Status incoming;
        if (!readStatus(json_, incoming)) return;
        if (statusSeen_) {
            const uint32_t step = incoming.seq - status.seq;
            if (step == 0 || step >= 0x80000000u) return;
        }
        const bool offline = incoming.wifi == WifiState::Disconnected ||
                             incoming.wifi == WifiState::Activating;
        if (offline && !offline_) offlineAt_ = now;
        offline_ = offline;
        statusSeen_ = true;
        statusAt_ = now;
        status = incoming;
        return;
    }
    if (!active()) return;
    const auto id = json_.string(json_.field(root, "id"));
    if (!validId(id)) return;
    if (type == "scan_result" && scanState == Scan::Pending && id == scanId_ &&
        !elapsed(now, scanAt_, kScanTime) && readScan(json_, networks)) {
        scanState = Scan::Complete;
    } else if (type == "credentials_result" && phase == Phase::Submitting && id == submitId_ &&
               !elapsed(now, submittedAt_, kCandidateTime) && readResult(json_, result)) {
        phase = result.accepted ? Phase::Succeeded : Phase::Failed;
        if (result.accepted) succeededAt_ = now;
    }
}

void Controller::tick(uint32_t now) {
    frames_.expire(now);
    if (!connected_) return;
    if (queued_ && (elapsed(now, tx_[first_].created, 2000) ||
                   (tx_[first_].kind == Kind::Submit && !fresh(now)))) {
        const auto kind = tx_[first_].kind;
        dropPacket();
        if (kind == Kind::Open) close("host_stale", now);
        if (kind == Kind::Scan && scanState == Scan::Pending) scanState = Scan::TimedOut;
        if (kind == Kind::Submit && phase == Phase::Submitting) {
            result.rejection = Rejection::Host;
            phase = Phase::Failed;
        }
    }
    if (active()) {
        if (elapsed(now, openedAt_, kSessionTime)) close("expired", now);
        else if (phase == Phase::Succeeded && elapsed(now, succeededAt_, kSuccessTime)) {
            close("success", now);
        } else if (elapsed(now, activityAt_, kIdleTime)) close("timeout", now);
        else {
            if (scanState == Scan::Pending && elapsed(now, scanAt_, kScanTime)) {
                scanState = Scan::TimedOut;
            }
            if (phase == Phase::Submitting && elapsed(now, submittedAt_, kCandidateTime)) {
                phase = Phase::Failed;
                result.rejection = Rejection::Timeout;
            }
            if (autoScan_ && scan(now) == Action::Ok) autoScan_ = false;
        }
    }
    if (!fresh(now) && elapsed(now, helloAt_, kHelloInterval) &&
        enqueue(Kind::Hello, "hello", nullptr, now)) helloAt_ = now;
}

void Controller::open(string_view session, uint32_t now) {
    if (!fresh(now)) return;
    // A distinct nonce starts a new bounded window. The setup button can
    // deliberately replace an idle window or reopen after an explicit result.
    if (phase == Phase::Submitting || status.provisioning == Provisioning::Validating) return;
    if (active()) close(phase == Phase::Succeeded ? "success" : "cancelled", now);
    if (!validId(session)) return;
    copyText(session_, session);
    char id[65];
    makeId(id);
    if (!enqueue(Kind::Open, "setup_open", id, now)) {
        forgetSession();
        return;
    }
    phase = Phase::Open;
    openedAt_ = activityAt_ = now;
    autoScan_ = true;
}

void Controller::cancel(uint32_t now) {
    if (active()) close(phase == Phase::Succeeded ? "success" : "user_cancelled", now);
}

Action Controller::scan(uint32_t now) {
    if (!active()) return Action::Closed;
    if (!fresh(now)) return Action::Stale;
    if (!canSubmit(now) || scanState == Scan::Pending) return Action::Busy;
    if (scanState != Scan::Idle && !elapsed(now, scanAt_, 3000)) return Action::RateLimited;
    char id[65];
    makeId(id);
    if (!enqueue(Kind::Scan, "scan_request", id, now)) return Action::Busy;
    copyText(scanId_, id);
    scanState = Scan::Pending;
    scanAt_ = activityAt_ = now;
    return Action::Ok;
}

bool Controller::canSubmit(uint32_t now) const {
    return active() && fresh(now) && phase != Phase::Submitting && phase != Phase::Succeeded &&
           status.provisioning != Provisioning::Validating;
}

Action Controller::submit(const Credentials& credentials, uint32_t now) {
    if (!active()) return Action::Closed;
    if (!fresh(now)) return Action::Stale;
    if (!canSubmit(now)) return Action::Busy;
    if (!validSsid(credentials.ssid) || !validPassword(credentials.password, credentials.security)) {
        return Action::Invalid;
    }
    char id[65];
    makeId(id);
    if (!enqueue(Kind::Submit, "credentials_submit", id, now, &credentials)) return Action::Busy;
    copyText(submitId_, id);
    phase = Phase::Submitting;
    submittedAt_ = activityAt_ = now;
    result = {};
    return Action::Ok;
}

void Controller::close(const char* reason, uint32_t now) {
    dropAll();
    if (helloSeen_) enqueue(Kind::Close, "setup_close", nullptr, now, nullptr, reason);
    forgetSession();
}

void Controller::forgetSession() {
    phase = Phase::Closed;
    scanState = Scan::Idle;
    networks.count = 0;
    result = {};
    autoScan_ = false;
    erase(session_, sizeof(session_));
    scanId_[0] = submitId_[0] = '\0';
}

void Controller::makeId(char (&id)[65]) {
    snprintf(id, sizeof(id), "%.48s-%lu", controllerBoot_, static_cast<unsigned long>(++request_));
}

bool Controller::enqueue(Kind kind, const char* type, const char* id, uint32_t now,
                         const Credentials* credentials, const char* reason) {
    if (queued_ == sizeof(tx_) / sizeof(tx_[0])) return false;
    auto& packet = tx_[(first_ + queued_) % (sizeof(tx_) / sizeof(tx_[0]))];
    Writer writer(packet.data, sizeof(packet.data));
    writer.add("{\"v\":1,\"type\":");
    writer.quoted(type);
    if (kind == Kind::Hello) {
        field(writer, "role", "controller");
        field(writer, "firmware", kFirmware);
        if (linkEpoch_) {
            char epochId[65];
            snprintf(epochId, sizeof(epochId), "%.52s-%lu", controllerBoot_,
                     static_cast<unsigned long>(linkEpoch_));
            field(writer, "boot_id", epochId);
        } else {
            field(writer, "boot_id", controllerBoot_);
        }
    } else {
        if (id) field(writer, "id", id);
        field(writer, "session", session_);
        if (kind == Kind::Open) field(writer, "source", "physical_button");
        if (reason) field(writer, "reason", reason);
        if (credentials) {
            field(writer, "ssid", credentials->ssid);
            field(writer, "password", credentials->password);
            field(writer, "security", securityName(credentials->security));
            writer.add(credentials->hidden ? ",\"hidden\":true" : ",\"hidden\":false");
        }
    }
    writer.add("}\n");
    if (!writer.ok()) {
        erase(packet.data, sizeof(packet.data));
        return false;
    }
    packet.kind = kind;
    packet.created = now;
    packet.length = writer.size();
    ++queued_;
    return true;
}

string_view Controller::outgoing() const {
    if (resync_) return kResync.substr(kResync.size() - resync_);
    if (!queued_) return {};
    const auto& packet = tx_[first_];
    return {packet.data + sent_, packet.length - sent_};
}

void Controller::sent(size_t count) {
    if (resync_) {
        resync_ -= count;
        return;
    }
    if (!queued_) return;
    sent_ += count;
    if (sent_ == tx_[first_].length) {
        if (tx_[first_].kind == Kind::Hello) helloSent_ = true;
        sent_ = 0;
        dropPacket();
    }
}

void Controller::dropPacket() {
    if (sent_) resync_ = kResync.size();
    erase(tx_[first_].data, sizeof(tx_[first_].data));
    first_ = (first_ + 1) % (sizeof(tx_) / sizeof(tx_[0]));
    --queued_;
    sent_ = 0;
}

void Controller::dropAll() {
    while (queued_) dropPacket();
}

}  // namespace printbox
