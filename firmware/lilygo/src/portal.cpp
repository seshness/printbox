#include "portal.hpp"

#include "portal_page.hpp"

#include <bootloader_random.h>
#include <esp_event.h>
#include <esp_mac.h>
#include <esp_random.h>
#include <esp_wifi.h>
#include <fcntl.h>
#include <lwip/sockets.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <cstdio>

namespace printbox {
namespace {

constexpr unsigned kApChannel = 1;
constexpr unsigned kWifiClients = 2;
constexpr uint32_t kHttpDeadline = 3500;
constexpr char kJsonType[] = "application/json; charset=utf-8";
constexpr char kFormType[] = "application/x-www-form-urlencoded";

sockaddr_in address(uint16_t port) {
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(port);
    addr.sin_addr.s_addr = inet_addr(kPortalHost);
    return addr;
}

int boundSocket(int type, uint16_t port) {
    const auto addr = address(port);
    const int fd = socket(AF_INET, type, 0);
    if (fd < 0) return -1;
    const int enable = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &enable, sizeof(enable));
    if (fcntl(fd, F_SETFL, O_NONBLOCK) == 0 &&
        bind(fd, reinterpret_cast<const sockaddr*>(&addr), sizeof(addr)) == 0 &&
        (type != SOCK_STREAM || listen(fd, 3) == 0)) return fd;
    ::close(fd);
    return -1;
}

const char* phaseName(Phase phase) {
    switch (phase) {
        case Phase::Open: return "open";
        case Phase::Submitting: return "submitting";
        case Phase::Succeeded: return "succeeded";
        case Phase::Failed: return "failed";
        default: return "closed";
    }
}

const char* scanName(Scan scan) {
    switch (scan) {
        case Scan::Pending: return "pending";
        case Scan::Complete: return "complete";
        case Scan::TimedOut: return "timeout";
        default: return "idle";
    }
}

const char* rejectionName(Rejection reason) {
    switch (reason) {
        case Rejection::Busy: return "busy";
        case Rejection::Credentials: return "credentials";
        case Rejection::Timeout: return "timeout";
        case Rejection::Association: return "association";
        case Rejection::Dhcp: return "dhcp";
        case Rejection::Host: return "host";
        default: return "connection";
    }
}

const char* phrase(int code) {
    switch (code) {
        case 200: return "OK";
        case 202: return "Accepted";
        case 302: return "Found";
        case 400: return "Bad Request";
        case 403: return "Forbidden";
        case 404: return "Not Found";
        case 405: return "Method Not Allowed";
        case 409: return "Conflict";
        case 410: return "Gone";
        case 411: return "Length Required";
        case 413: return "Content Too Large";
        case 415: return "Unsupported Media Type";
        case 429: return "Too Many Requests";
        case 431: return "Request Header Fields Too Large";
        default: return "Service Unavailable";
    }
}

bool formContentType(string_view type) {
    return type == kFormType || type == "application/x-www-form-urlencoded;charset=UTF-8" ||
           type == "application/x-www-form-urlencoded; charset=UTF-8";
}

void hardwareRandom(uint8_t* out, size_t size) {
    // The internal noise source supplies entropy while both radios are off.
    bootloader_random_enable();
    esp_fill_random(out, size);
    bootloader_random_disable();
}

}  // namespace

void randomHex(char* out, size_t bytes) {
    static constexpr char hex[] = "0123456789abcdef";
    uint8_t raw[16];
    if (bytes > sizeof(raw)) return;
    hardwareRandom(raw, bytes);
    for (size_t i = 0; i < bytes; ++i) {
        *out++ = hex[raw[i] >> 4];
        *out++ = hex[raw[i] & 15];
    }
    *out = 0;
    erase(raw, sizeof(raw));
}

void Portal::begin() {
    const auto netifInit = esp_netif_init();
    if (netifInit != ESP_OK && netifInit != ESP_ERR_INVALID_STATE) return;
    const auto eventInit = esp_event_loop_create_default();
    if (eventInit != ESP_OK && eventInit != ESP_ERR_INVALID_STATE) return;
    netif_ = esp_netif_create_default_wifi_ap();
    uint8_t mac[6]{};
    if (esp_efuse_mac_get_default(mac) != ESP_OK) return;
    snprintf(ssid_, sizeof(ssid_), "Printer-Setup-%02X%02X", unsigned(mac[4]), unsigned(mac[5]));
}

bool Portal::start(uint32_t now) {
    if (!netif_ || !ssid_[0] || wifiInitialized_) return false;
    static constexpr char alphabet[] = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
    uint8_t passwordRandom[sizeof(password_) - 1];
    hardwareRandom(passwordRandom, sizeof(passwordRandom));
    for (size_t i = 0; i < sizeof(passwordRandom); ++i) {
        password_[i] = alphabet[passwordRandom[i] & 31];
    }
    erase(passwordRandom, sizeof(passwordRandom));
    randomHex(session_, 16);
    randomHex(csrf_, 16);

    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    init.nvs_enable = 0;
    wifiInitialized_ = esp_wifi_init(&init) == ESP_OK;

    wifi_config_t config{};
    config.ap.ssid_len = strlen(ssid_);
    memcpy(config.ap.ssid, ssid_, config.ap.ssid_len);
    memcpy(config.ap.password, password_, strlen(password_));
    config.ap.authmode = WIFI_AUTH_WPA2_PSK;
    config.ap.pairwise_cipher = WIFI_CIPHER_TYPE_CCMP;
    config.ap.channel = kApChannel;
    config.ap.max_connection = kWifiClients;
    config.ap.beacon_interval = 100;

    const auto ap = address(0);
    esp_netif_ip_info_t ip{};
    ip.ip.addr = ip.gw.addr = ap.sin_addr.s_addr;
    ip.netmask.addr = inet_addr("255.255.255.0");
    esp_netif_dns_info_t dns{};
    dns.ip.type = ESP_IPADDR_TYPE_V4;
    dns.ip.u_addr.ip4.addr = ip.ip.addr;
    uint8_t offerDns = 1;
    const bool configured = wifiInitialized_ &&
        esp_netif_set_ip_info(netif_, &ip) == ESP_OK &&
        esp_netif_set_dns_info(netif_, ESP_NETIF_DNS_MAIN, &dns) == ESP_OK &&
        esp_netif_dhcps_option(netif_, ESP_NETIF_OP_SET,
            ESP_NETIF_DOMAIN_NAME_SERVER, &offerDns, sizeof(offerDns)) == ESP_OK &&
        esp_wifi_set_storage(WIFI_STORAGE_RAM) == ESP_OK &&
        esp_wifi_set_mode(WIFI_MODE_AP) == ESP_OK &&
        esp_wifi_set_config(WIFI_IF_AP, &config) == ESP_OK;
    erase(&config, sizeof(config));
    if (configured) wifiStarted_ = esp_wifi_start() == ESP_OK;
    if (wifiStarted_) {
        listener_ = boundSocket(SOCK_STREAM, 80);
        dns_ = boundSocket(SOCK_DGRAM, 53);
    }
    if (listener_ < 0 || dns_ < 0) {
        stop();
        return false;
    }
    rateAt_ = now;
    lastPost_ = now - 1000;
    httpCount_ = dnsCount_ = 0;
    return true;
}

void Portal::stop() {
    for (auto& client : clients_) disconnect(client);
    if (listener_ >= 0) ::close(listener_);
    if (dns_ >= 0) ::close(dns_);
    listener_ = dns_ = -1;
    if (wifiStarted_) {
        const auto result = esp_wifi_stop();
        wifiStarted_ = result != ESP_OK && result != ESP_ERR_WIFI_NOT_INIT;
    }
    if (wifiInitialized_ && !wifiStarted_) {
        const auto result = esp_wifi_deinit();
        wifiInitialized_ = result != ESP_OK && result != ESP_ERR_WIFI_NOT_INIT;
    }
    closing_ = false;
    erase(password_, sizeof(password_));
    erase(session_, sizeof(session_));
    erase(csrf_, sizeof(csrf_));
}

void Portal::poll(Controller& controller, uint32_t now) {
    if (!running()) {
        if (wifiInitialized_) stop();
        return;
    }
    if (!controller.active() && (!closing_ || elapsed(now, closeAt_, 250))) {
        stop();
        return;
    }
    if (elapsed(now, rateAt_, 2000)) {
        rateAt_ = now;
        httpCount_ = dnsCount_ = 0;
    }
    if (!closing_) {
        pollDns();
        for (auto& client : clients_) {
            if (client.fd >= 0) continue;
            const int fd = accept(listener_, nullptr, nullptr);
            if (fd < 0) break;
            if (fcntl(fd, F_SETFL, O_NONBLOCK) == 0) {
                client.fd = fd;
                client.started = now;
            } else ::close(fd);
            break;
        }
    }
    for (auto& client : clients_) {
        if (client.fd >= 0) pollClient(client, controller, now);
    }
}

void Portal::pollDns() {
    uint8_t packet[529];
    sockaddr_in peer{};
    socklen_t peerLength = sizeof(peer);
    const int size = recvfrom(dns_, packet, 513, 0, reinterpret_cast<sockaddr*>(&peer), &peerLength);
    if (size <= 0 || dnsCount_ >= 48) return;
    ++dnsCount_;
    const size_t length = dnsResponse(packet, size, sizeof(packet));
    if (length) sendto(dns_, packet, length, 0, reinterpret_cast<sockaddr*>(&peer), peerLength);
}

void Portal::disconnect(Client& client) {
    if (client.fd < 0) return;
    ::close(client.fd);
    client.fd = -1;
    erase(client.input, client.received);
    if (client.body.data() == client.payload) erase(client.payload, client.body.size());
    client.body = {};
    client.received = client.headerLength = client.written = 0;
}

void Portal::pollClient(Client& client, Controller& controller, uint32_t now) {
    if (elapsed(now, client.started, kHttpDeadline)) {
        disconnect(client);
        return;
    }
    if (client.headerLength) {
        const bool header = client.written < client.headerLength;
        const string_view remaining = header
            ? string_view(client.header + client.written, client.headerLength - client.written)
            : client.body.substr(client.written - client.headerLength);
        const int count = send(client.fd, remaining.data(), std::min<size_t>(remaining.size(), 1024), 0);
        if (count > 0) {
            client.written += count;
            if (client.written == client.headerLength + client.body.size()) disconnect(client);
        } else if (count == 0 || (errno != EAGAIN && errno != EWOULDBLOCK)) disconnect(client);
        return;
    }
    if (closing_) {
        disconnect(client);
        return;
    }
    const int count = recv(client.fd, client.input + client.received,
                           std::min<size_t>(sizeof(client.input) - client.received, 1024), 0);
    if (count <= 0) {
        if (count == 0 || (errno != EAGAIN && errno != EWOULDBLOCK)) disconnect(client);
        return;
    }
    client.received += count;
    Request request;
    const int parsed = parseRequest({client.input, client.received}, request);
    if (!parsed) return;
    if (httpCount_ >= 24) error(client, 429, "Too many requests. Wait a moment.");
    else {
        ++httpCount_;
        if (parsed != 200) error(client, parsed, "Invalid setup request.");
        else handle(client, request, controller, now);
    }
    erase(client.input, client.received);
    client.received = 0;
}

void Portal::reply(Client& client, int code, const char* type, string_view body, bool redirect) {
    const int size = snprintf(client.header, sizeof(client.header),
        "HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %u\r\nConnection: close\r\n"
        "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
        "X-Frame-Options: DENY\r\nReferrer-Policy: no-referrer\r\n"
        "Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'\r\n%s\r\n",
        code, phrase(code), type, static_cast<unsigned>(body.size()),
        redirect ? "Location: http://192.168.4.1/\r\n" : "");
    if (size <= 0 || static_cast<size_t>(size) >= sizeof(client.header)) {
        disconnect(client);
        return;
    }
    client.headerLength = size;
    client.body = body;
}

void Portal::error(Client& client, int code, string_view message) {
    Writer writer(client.payload, sizeof(client.payload));
    writer.add("{\"message\":");
    writer.quoted(message);
    writer.add("}");
    reply(client, code, kJsonType, {client.payload, writer.size()});
}

void Portal::state(Client& client, Controller& controller, uint32_t now) {
    Writer writer(client.payload, sizeof(client.payload));
    const bool fresh = controller.fresh(now);
    writer.add("{\"csrf\":");
    writer.quoted(csrf_);
    writer.add(fresh ? ",\"fresh\":true" : ",\"fresh\":false");
    writer.add(controller.canSubmit(now) ? ",\"can_submit\":true" : ",\"can_submit\":false");
    writer.add(",\"wifi\":");
    writer.quoted(wifiName(fresh ? controller.status.wifi : WifiState::Unknown));
    writer.add(",\"ssid\":");
    writer.quoted(fresh ? controller.status.ssid : "");
    writer.add(",\"phase\":");
    writer.quoted(phaseName(controller.phase));
    writer.add(",\"scan\":");
    writer.quoted(scanName(controller.scanState));
    writer.add(",\"rejection\":");
    writer.quoted(rejectionName(controller.result.rejection));
    writer.add(",\"internet\":");
    writer.quoted(internetName(controller.result.internet));
    writer.add(",\"networks\":[");
    for (size_t i = 0; i < controller.networks.count; ++i) {
        const auto& network = controller.networks.entries[i];
        if (i) writer.add(",");
        writer.add("{\"ssid\":");
        writer.quoted(network.ssid);
        writer.add(",\"security\":");
        writer.quoted(securityName(network.security));
        writer.add(",\"signal\":");
        writer.number(network.signal);
        writer.add("}");
    }
    writer.add("]}");
    if (writer.ok()) reply(client, 200, kJsonType, {client.payload, writer.size()});
    else error(client, 503, "Setup status unavailable.");
}

void Portal::handle(Client& client, const Request& request, Controller& controller, uint32_t now) {
    if (!controller.active()) {
        error(client, 410, "Setup ended. Hold SETUP on the display to open it again.");
        return;
    }
    if (request.method == "GET") {
        if (request.path.substr(0, 5) == "/api/") {
            if (!sameOrigin(request)) error(client, 403, "Open the setup address shown on the display.");
            else if (request.path == "/api/state") state(client, controller, now);
            else error(client, 404, "Setup page not found.");
        } else if (portalHost(request.host) && request.path == "/favicon.ico") {
            error(client, 404, "Setup page not found.");
        } else if (!portalHost(request.host) || (request.path != "/" && request.path != "/app.js")) {
            reply(client, 302, "text/plain; charset=utf-8", "Open http://192.168.4.1/", true);
        } else if (request.path == "/") {
            reply(client, 200, "text/html; charset=utf-8", kPage);
        } else {
            reply(client, 200, "application/javascript; charset=utf-8", kScript);
        }
        return;
    }
    if (request.method != "POST") {
        error(client, 405, "This method is unavailable.");
        return;
    }
    if (!authorizedPost(request, csrf_)) {
        error(client, 403, "Reload the setup page and try again.");
        return;
    }
    if (!elapsed(now, lastPost_, 1000)) {
        error(client, 429, "Wait a moment and try again.");
        return;
    }
    lastPost_ = now;
    Action action;
    if (request.path == "/api/credentials") {
        if (!formContentType(request.contentType)) {
            error(client, 415, "Use the Wi-Fi setup form.");
            return;
        }
        Credentials credentials;
        action = readForm(request.body, credentials) ? controller.submit(credentials, now) : Action::Invalid;
    } else if (!request.body.empty()) {
        action = Action::Invalid;
    } else if (request.path == "/api/scan") {
        action = controller.scan(now);
    } else if (request.path == "/api/cancel") {
        controller.cancel(now);
        closing_ = true;
        closeAt_ = now;
        action = Action::Ok;
    } else {
        error(client, 404, "Setup page not found.");
        return;
    }
    switch (action) {
        case Action::Ok: reply(client, 202, kJsonType, "{}"); break;
        case Action::Closed: error(client, 410, "Setup ended."); break;
        case Action::Stale: error(client, 503, "Computer not responding. Check its power."); break;
        case Action::Busy: error(client, 409, "The computer is busy. Wait a moment."); break;
        case Action::RateLimited: error(client, 429, "Wait a moment and try again."); break;
        case Action::Invalid: error(client, 400, "Check the Wi-Fi name and password. Use 8–63 printable ASCII characters for the password, or a 64-digit hex key for WPA2."); break;
    }
}

}  // namespace printbox
