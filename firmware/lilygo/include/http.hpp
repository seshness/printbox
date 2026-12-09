#pragma once

#include "protocol.hpp"

namespace printbox {

constexpr char kPortalHost[] = "192.168.4.1";
constexpr char kPortalOrigin[] = "http://192.168.4.1";
constexpr size_t kHttpHeader = 2048;
constexpr size_t kHttpBody = 512;

struct Request {
    string_view method, path, host, origin, token, fetchSite, contentType, body;
    bool hasLength = false;
};

// Return zero for an incomplete request, 200 for complete, or an HTTP error.
int parseRequest(string_view input, Request& request);
bool portalHost(string_view host);
bool sameOrigin(const Request& request);
bool authorizedPost(const Request& request, string_view csrf);
bool readForm(string_view body, Credentials& credentials);
size_t dnsResponse(uint8_t* packet, size_t length, size_t capacity);

}  // namespace printbox
