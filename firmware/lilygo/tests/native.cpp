#include "controller.hpp"
#include "http.hpp"

#include <cassert>
#include <cstdio>
#include <string>

using namespace printbox;

namespace {

constexpr char hostHello[] = R"({"v":1,"type":"hello","role":"host","software":"1.0.0","boot_id":"host-10"})";
constexpr char nextHostHello[] = R"({"v":1,"type":"hello","role":"host","software":"1.0.0","boot_id":"host-11"})";
bool printFrames = false;

void report(const char* message) {
    if (!printFrames) puts(message);
}

std::string status(uint32_t seq, const char* wifi = "ip_ready") {
    return "{\"v\":1,\"type\":\"status\",\"seq\":" + std::to_string(seq) +
           ",\"wifi\":{\"state\":\"" + wifi + "\",\"ssid\":\"Example-Home\",\"signal\":82,\"rssi_dbm\":-54},"
           "\"tailscale\":{\"state\":\"running\",\"peer\":\"unknown\"},\"internet\":\"unknown\","
           "\"printer\":{\"state\":\"idle\",\"queue_depth\":0},\"provisioning\":\"open\",\"setup_hint\":false}";
}

void feed(Controller& c, string_view frame, uint32_t now) {
    for (char byte : frame) c.receive(byte, now);
    c.receive('\n', now);
}

std::string tx(Controller& c) {
    std::string frame(c.outgoing());
    c.sent(frame.size());
    if (printFrames && frame != "!\n") printf("%s", frame.c_str());
    return frame;
}

void expect(string_view text, string_view part) {
    assert(text.find(part) != string_view::npos);
}

std::string field(std::string input, string_view key) {
    Json json;
    assert(json.parse(input.data(), input.size()));
    return std::string(json.string(json.field(json.root(), key)));
}

void attach(Controller& c, uint32_t now, uint32_t seq = 1, const char* wifi = "ip_ready") {
    c.begin("esp-test");
    c.link(true, now);
    feed(c, hostHello, now);
    feed(c, status(seq, wifi), now);
    assert(!c.fresh(now));
    c.tick(now);
    const auto hello = tx(c);
    expect(hello, R"("boot_id":"esp-test")");
    expect(hello, R"("firmware":"1.0.1")");
    expect(hello, R"("role":"controller")");
    feed(c, status(seq, wifi), now);
    assert(!c.fresh(now));
    feed(c, hostHello, now);
    feed(c, status(seq, wifi), now);
    assert(c.fresh(now));
}

Credentials sample() {
    Credentials credentials;
    copyText(credentials.ssid, u8"Home \u00e9 \"\\");
    copyText(credentials.password, "FakePass+123");
    credentials.security = Security::Wpa3;
    credentials.hidden = true;
    return credentials;
}

void codec() {
    FrameReader frame;
    for (size_t i = 0; i < kMaxFrame; ++i) assert(!frame.push(' ', 10));
    assert(frame.push('\n', 11));
    assert(frame.size() == kMaxFrame);
    for (size_t i = 0; i <= kMaxFrame; ++i) assert(!frame.push('a', 20));
    assert(!frame.push('\n', 20));
    assert(!frame.push('a', UINT32_MAX - 5));
    assert(!frame.push('\n', 1995));
    assert(!frame.push('{', 2000));
    assert(!frame.push('}', 2999));
    assert(frame.push('\n', 3000));
    assert(string_view(frame.data(), frame.size()) == "{}");

    Json json;
    std::string read = R"({"value":"\uD83D\uDE42","last":true})";
    assert(json.parse(read.data(), read.size()));
    assert(json.string(json.field(json.root(), "value")) == u8"\U0001f642");
    bool value;
    assert(json.boolValue(json.field(json.root(), "last"), value) && value);
    for (std::string bad : {R"({"x":"\uD800"})", R"({"x":"\uDE42"})",
                            R"({"x":1,"\u0078":2})", R"({"x":01})", R"({"x":1.})",
                            R"({"x":true}) extra", R"({"x": {},})", R"({'x': 1})",
                            "{\"x\":\"\xed\xa0\x80\"}", "{\"x\":\"\xf0\x8f\xbf\xbf\"}"}) {
        assert(!json.parse(bad.data(), bad.size()));
    }
    assert(!validSsid("x\x7f"));
    assert(!validSsid("x\xc2\x80"));
    assert(!validSsid(std::string(33, 'a')));
    assert(validSsid(std::string(32, 'a')));
    assert(validSsid(u8"عائلة 家"));
    assert(validPassword(std::string(64, 'a'), Security::Wpa2));
    assert(!validPassword(std::string(64, 'a'), Security::Wpa3));
    assert(!validPassword(std::string(64, 'g'), Security::Wpa2));
    assert(!validPassword("1234567", Security::Wpa2));
    report("PASS UTF-8, JSON grammar, size, fragmentation, resynchronization and timeout");
}

void transactions() {
    Controller c;
    attach(c, 0, UINT32_MAX);
    feed(c, status(0), 50);
    assert(c.status.seq == 0);
    assert(c.status.signal == 82 && c.status.hasRssi);

    c.open("physical1", 100);
    expect(tx(c), R"("source":"physical_button")");
    c.tick(100);
    auto scan = tx(c);
    expect(scan, R"("session":"physical1")");
    const auto scanId = field(scan, "id");
    assert(c.scan(110) == Action::Busy);
    feed(c, R"({"v":1,"type":"scan_result","id":"wrong","networks":[]})", 300);
    assert(c.scanState == Scan::Pending);
    feed(c, status(1), 10000);
    feed(c, status(2), 20000);
    const auto result = "{\"v\":1,\"type\":\"scan_result\",\"id\":\"" + scanId +
        "\",\"networks\":[{\"ssid\":\"<script>Wi-Fi</script>\",\"security\":\"wpa2-personal\",\"signal\":80},"
        "{\"ssid\":\"Public\",\"security\":\"open\",\"signal\":90}]}";
    feed(c, result, 23000);
    assert(c.scanState == Scan::Complete && c.networks.count == 2);
    assert(string_view(c.networks.entries[0].ssid) == "<script>Wi-Fi</script>");
    assert(c.networks.entries[1].security == Security::Open);
    assert(c.submit(sample(), 23001) == Action::Ok);
    assert(c.submit(sample(), 23002) == Action::Busy);
    auto submitted = tx(c);
    assert(field(submitted, "ssid") == sample().ssid);
    expect(submitted, R"("hidden":true)");
    expect(submitted, R"("security":"wpa3-personal")");
    expect(submitted, R"("session":"physical1")");
    const auto first = field(submitted, "id");
    const std::string rejection = "{\"v\":1,\"type\":\"credentials_result\",\"id\":\"" + first +
                                  "\",\"result\":\"rejected\",\"reason\":\"dhcp_failed\"}";
    feed(c, rejection, 23020);
    assert(c.phase == Phase::Failed && c.result.rejection == Rejection::Dhcp);
    assert(c.submit(sample(), 24000) == Action::Ok);
    submitted = tx(c);
    const auto second = field(submitted, "id");
    assert(first != second);
    feed(c, rejection, 24001);
    assert(c.phase == Phase::Submitting);
    feed(c, "{\"v\":1,\"type\":\"credentials_result\",\"id\":\"" + second +
             "\",\"result\":\"accepted\",\"internet\":\"degraded\"}", 24002);
    assert(c.phase == Phase::Succeeded && c.result.internet == Internet::Degraded);
    c.tick(34001);
    assert(c.active() && c.outgoing().empty());
    c.tick(34002);
    assert(!c.active());
    expect(tx(c), R"("reason":"success")");
    report("PASS serial handshake, scan IDs, WPA3 forwarding, single candidate, DHCP rejection, retry and delayed success close");
}

void heartbeatAndRecovery() {
    Controller c;
    attach(c, 0);
    c.open("old", 100);
    expect(tx(c), R"("session":"old")");
    c.tick(100);
    tx(c);
    feed(c, hostHello, 10'000);
    feed(c, status(1), 10'000); // Replay cannot extend the heartbeat.
    assert(c.active() && c.outgoing().empty());
    assert(c.fresh(14'999));
    assert(!c.fresh(15'000));
    assert(c.submit(sample(), 15'000) == Action::Stale);
    c.tick(15'000);
    assert(field(tx(c), "boot_id") == "esp-test");
    feed(c, hostHello, 15'010);
    feed(c, status(2), 15'020);
    assert(c.active() && c.fresh(15'020) && c.outgoing().empty());
    feed(c, nextHostHello, 15'030);
    assert(!c.active() && !c.fresh(15'030));
    feed(c, status(1), 15'040); // Accepted after host's boot ID changes.
    assert(c.fresh(15'040));

    c.open("before-overflow", 16'000);
    tx(c);
    assert(c.submit(sample(), 16'001) == Action::Ok);
    c.sent(c.outgoing().size() - 1); // Bytes of a candidate queued, but LF still pending.
    c.link(false, 16'002); // The UART-equivalent RX-overflow path while TTY stays open.
    c.link(true, 16'002);
    assert(!c.active());
    feed(c, nextHostHello, 16'002);
    feed(c, status(2), 16'002);
    assert(!c.fresh(16'002));
    c.tick(16'002);
    assert(tx(c) == "!\n");
    auto newHello = tx(c);
    assert(field(newHello, "boot_id") == "esp-test-1");
    assert(c.outgoing().empty());
    feed(c, nextHostHello, 16'003);
    feed(c, status(3), 16'003);
    assert(c.fresh(16'003));
    assert(c.submit(sample(), 16'004) == Action::Closed);
    c.open("after-overflow", 16'005);
    expect(tx(c), R"("session":"after-overflow")");
    report("PASS 15-second heartbeat, repeated hello, host boot reset and controller hello rotation on RX overflow");
}

void deadlines() {
    Controller c;
    const uint32_t start = UINT32_MAX - 150;
    attach(c, start, 1, "disconnected");
    assert(!c.offline(start));
    c.open("idle", start);
    tx(c);
    c.tick(start);
    tx(c);
    c.tick(start + kScanTime);
    assert(c.scanState == Scan::TimedOut);
    tx(c); // Hello retry while waiting for fresh status.
    feed(c, status(2, "disconnected"), start + kIdleTime);
    assert(c.offline(start + kIdleTime));
    c.tick(start + kIdleTime);
    assert(!c.active());
    expect(tx(c), R"("reason":"timeout")");

    c.open("absolute", start + kIdleTime);
    tx(c);
    for (uint32_t i = 0; i < kSessionTime; i += kIdleTime / 2) {
        const uint32_t now = start + kIdleTime + i;
        feed(c, status(3 + i / (kIdleTime / 2)), now);
        c.tick(now);
        if (i != 0) assert(c.scan(now) == Action::Ok);
        tx(c);
        c.tick(now + kScanTime);
        tx(c);
    }
    c.tick(start + kIdleTime + kSessionTime);
    assert(!c.active());
    expect(tx(c), R"("reason":"expired")");

    const uint32_t now = start + kIdleTime + kSessionTime + 100;
    tx(c);
    feed(c, status(20), now);
    c.open("candidate-timeout", now);
    tx(c);
    assert(c.submit(sample(), now) == Action::Ok);
    tx(c);
    c.tick(now + kCandidateTime);
    assert(c.phase == Phase::Failed && c.result.rejection == Rejection::Timeout);
    tx(c);
    c.tick(now + kIdleTime);
    expect(tx(c), R"("reason":"timeout")");
    assert(!c.active()); // A host result or timeout does not count as user activity.
    tx(c);
    feed(c, status(21), now + kIdleTime + 1);
    c.open("cancel", now + kIdleTime + 1);
    tx(c);
    c.cancel(now + kIdleTime + 2);
    expect(tx(c), R"("reason":"user_cancelled")");
    report("PASS scan, candidate, idle and absolute deadlines, cancellation, grace and monotonic wrap");
}

void gesture() {
    Button button;
    button.begin(true, 0);
    assert(button.update(false, 5, true) == ButtonEvent::None);
    assert(button.update(false, 35, true) == ButtonEvent::None);
    assert(button.update(true, 50, true) == ButtonEvent::None);
    assert(button.update(false, 60, true) == ButtonEvent::None);
    assert(button.update(true, 70, true) == ButtonEvent::None);
    assert(button.update(true, 100, true) == ButtonEvent::Press);
    assert(button.update(false, 3'069, true) == ButtonEvent::None);
    assert(button.update(false, 3'099, true) == ButtonEvent::ShortRelease);
    assert(button.update(true, 4'000, true) == ButtonEvent::None);
    assert(button.update(true, 4'030, true) == ButtonEvent::Press);
    assert(button.update(true, 7'000, true) == ButtonEvent::None);
    assert(button.update(false, 7'000, true) == ButtonEvent::None);
    assert(button.update(false, 7'030, true) == ButtonEvent::SetupRelease);
    assert(button.update(false, 7'031, true) == ButtonEvent::None);
    assert(button.update(true, 8'000, true) == ButtonEvent::None);
    assert(button.update(true, 8'030, true) == ButtonEvent::Press);
    assert(button.update(true, 11'000, true) == ButtonEvent::None);
    assert(button.update(false, 18'000, true) == ButtonEvent::None);
    assert(button.update(false, 18'030, true) == ButtonEvent::LongRelease);
    assert(button.update(false, 18'031, true) == ButtonEvent::None);
    report("PASS button debounce, boot-held input, exact release thresholds and single action");
}

void web() {
    Request request;
    const std::string form = "ssid=Home+%C3%A9+%2B&password=FakePass%26123&security=wpa3-personal&hidden=1";
    const std::string http = "POST /api/credentials HTTP/1.1\r\nHost: 192.168.4.1\r\nOrigin: "
        "http://192.168.4.1\r\nSec-Fetch-Site: same-origin\r\nX-Csrf-Token: example\r\nContent-Length: " +
        std::to_string(form.size()) + "\r\n\r\n" + form;
    for (size_t i = 0; i < http.size(); ++i) assert(parseRequest(string_view(http).substr(0, i), request) == 0);
    assert(parseRequest(http, request) == 200 && authorizedPost(request, "example"));
    Credentials credentials;
    assert(readForm(request.body, credentials));
    assert(string_view(credentials.ssid) == u8"Home \u00e9 +");
    assert(string_view(credentials.password) == "FakePass&123" && credentials.hidden);
    assert(!authorizedPost(request, "invalid"));
    request.origin = "http://example.org";
    assert(!authorizedPost(request, "example"));
    request.origin = "null";
    assert(!authorizedPost(request, "example"));
    request.origin = kPortalOrigin;
    request.host = "example.org";
    assert(!sameOrigin(request));
    request.host = kPortalHost;
    request.fetchSite = "cross-site";
    assert(!sameOrigin(request));
    assert(parseRequest(http + "extra", request) == 400);
    assert(parseRequest(std::string(kHttpHeader, 'a'), request) == 431);
    assert(parseRequest("POST / HTTP/1.1\r\nHost: 192.168.4.1\r\nContent-Length: 513\r\n\r\n", request) == 413);
    assert(parseRequest("POST / HTTP/1.1\r\nHost: 192.168.4.1\r\n\r\n", request) == 411);
    assert(parseRequest("GET / HTTP/1.1\r\nHost: 192.168.4.1\r\nHost: example.org\r\n\r\n", request) == 400);
    assert(parseRequest("POST / HTTP/1.1\r\nHost: 192.168.4.1\r\nTransfer-Encoding: chunked\r\n\r\n", request) == 400);
    assert(!readForm(form + "&ssid=duplicate", credentials));
    assert(!readForm(form + "&", credentials));
    assert(!readForm("ssid=%00&password=FakePass123&security=wpa2-personal&hidden=0", credentials));
    assert(!readForm("ssid=%C0%80&password=FakePass123&security=wpa2-personal&hidden=0", credentials));
    assert(!readForm("ssid=%&password=FakePass123&security=wpa2-personal&hidden=0", credentials));
    assert(!readForm("ssid=ok&password=abcdefgh&security=open&hidden=0", credentials));

    uint8_t dns[64] = {0, 17, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 3, 'w', 'w', 'w', 0, 0, 1, 0, 1};
    const auto length = dnsResponse(dns, 21, sizeof(dns));
    assert(length == 37 && dns[7] == 1 && dns[33] == 192 && dns[36] == 1);
    dns[2] = 1;
    dns[7] = 0;
    dns[18] = 28;
    assert(dnsResponse(dns, 21, sizeof(dns)) == 21 && dns[7] == 0);
    dns[2] = 1;
    dns[12] = 0xc0;
    assert(!dnsResponse(dns, 21, sizeof(dns)));
    report("PASS bounded HTTP parsing, decoded form validation, origin and CSRF checks and captive DNS");
}

}  // namespace

int main(int argc, char** argv) {
    printFrames = argc == 2 && string_view(argv[1]) == "--frames";
    if (!printFrames) {
        codec();
        gesture();
        web();
    }
    transactions();
    heartbeatAndRecovery();
    deadlines();
}
