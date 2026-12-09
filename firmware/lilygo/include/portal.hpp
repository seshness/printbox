#pragma once

#include "controller.hpp"
#include "http.hpp"

#include <esp_netif.h>

namespace printbox {

void randomHex(char* out, size_t bytes);

class Portal {
public:
    void begin();
    bool start(uint32_t now);
    void stop();
    void poll(Controller& controller, uint32_t now);

    bool running() const { return listener_ >= 0; }
    const char* ssid() const { return ssid_; }
    const char* password() const { return password_; }
    const char* session() const { return session_; }

private:
    struct Client {
        int fd = -1;
        uint32_t started = 0;
        char input[kHttpHeader + kHttpBody]{};
        size_t received = 0;
        char header[640]{};
        char payload[4096]{};
        string_view body;
        size_t headerLength = 0;
        size_t written = 0;
    };

    esp_netif_t* netif_ = nullptr;
    bool wifiInitialized_ = false;
    bool wifiStarted_ = false;
    bool closing_ = false;
    uint32_t closeAt_ = 0;
    int listener_ = -1;
    int dns_ = -1;
    Client clients_[3];
    char ssid_[24]{};
    char password_[17]{};
    char session_[33]{};
    char csrf_[33]{};
    uint32_t rateAt_ = 0;
    uint32_t lastPost_ = 0;
    uint8_t httpCount_ = 0;
    uint8_t dnsCount_ = 0;

    void handle(Client& client, const Request& request, Controller& controller, uint32_t now);
    void state(Client& client, Controller& controller, uint32_t now);
    void pollClient(Client& client, Controller& controller, uint32_t now);
    void pollDns();
    static void disconnect(Client& client);
    static void reply(Client& client, int code, const char* type, string_view body, bool redirect = false);
    static void error(Client& client, int code, string_view message);
};

}  // namespace printbox
