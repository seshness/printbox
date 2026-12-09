#include "http.hpp"

namespace printbox {
namespace {

bool asciiEqual(string_view a, string_view b) {
    if (a.size() != b.size()) return false;
    for (size_t i = 0; i < a.size(); ++i) {
        char c = a[i];
        if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
        if (c != b[i]) return false;
    }
    return true;
}

string_view trim(string_view text) {
    while (!text.empty() && (text.front() == ' ' || text.front() == '\t')) text.remove_prefix(1);
    while (!text.empty() && (text.back() == ' ' || text.back() == '\t')) text.remove_suffix(1);
    return text;
}

bool headerName(string_view key) {
    if (key.empty()) return false;
    for (char c : key) {
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') ||
              string_view("!#$%&'*+-.^_`|~").find(c) != string_view::npos)) return false;
    }
    return true;
}

template <size_t Capacity>
bool decodeForm(string_view value, char (&out)[Capacity]) {
    size_t written = 0;
    for (size_t i = 0; i < value.size(); ++i) {
        char c = value[i];
        if (c == '%') {
            if (value.size() - i < 3) return false;
            const int high = hexDigit(value[++i]);
            const int low = hexDigit(value[++i]);
            if (high < 0 || low < 0) return false;
            c = static_cast<char>((high << 4) | low);
        } else if (c == '+') c = ' ';
        if (c == 0 || written == Capacity - 1) return false;
        out[written++] = c;
    }
    out[written] = 0;
    return true;
}

}  // namespace

int parseRequest(string_view input, Request& request) {
    const auto end = input.find("\r\n\r\n");
    if (end == string_view::npos) return input.size() >= kHttpHeader ? 431 : 0;
    const size_t headerSize = end + 4;
    if (headerSize > kHttpHeader) return 431;
    const auto lineEnd = input.find("\r\n");
    const auto first = input.substr(0, lineEnd);
    const auto methodEnd = first.find(' ');
    const auto pathEnd = first.rfind(' ');
    if (methodEnd == string_view::npos || methodEnd == pathEnd) return 400;
    const auto version = first.substr(pathEnd + 1);
    Request result;
    result.method = first.substr(0, methodEnd);
    result.path = first.substr(methodEnd + 1, pathEnd - methodEnd - 1);
    if (version != "HTTP/1.1" && version != "HTTP/1.0") return 400;
    if (result.path.empty() || result.path.front() != '/' || result.path.size() > 200 ||
        !headerName(result.method)) return 400;
    for (unsigned char c : result.path) if (c <= 0x20 || c >= 0x7f || c == '\\') return 400;

    size_t offset = lineEnd + 2;
    uint64_t contentLength = 0;
    while (offset < end) {
        const auto next = input.find("\r\n", offset);
        const auto line = input.substr(offset, next - offset);
        offset = next + 2;
        const auto colon = line.find(':');
        if (colon == string_view::npos) return 400;
        const auto key = line.substr(0, colon);
        const auto value = trim(line.substr(colon + 1));
        if (!headerName(key)) return 400;
        for (unsigned char c : value) {
            if ((c < 0x20 && c != '\t') || c == 0x7f) return 400;
        }
        string_view* field = nullptr;
        if (asciiEqual(key, "host")) field = &result.host;
        else if (asciiEqual(key, "origin")) field = &result.origin;
        else if (asciiEqual(key, "x-csrf-token")) field = &result.token;
        else if (asciiEqual(key, "sec-fetch-site")) field = &result.fetchSite;
        else if (asciiEqual(key, "content-type")) field = &result.contentType;
        else if (asciiEqual(key, "transfer-encoding") || asciiEqual(key, "expect")) return 400;
        else if (asciiEqual(key, "content-length")) {
            if (result.hasLength || !unsignedNumber(value, contentLength)) return 400;
            result.hasLength = true;
            if (contentLength > kHttpBody) return 413;
        }
        if (field) {
            if (!field->empty() || value.empty()) return 400;
            *field = value;
        }
    }

    if (version == "HTTP/1.1" && result.host.empty()) return 400;
    if (result.method == "POST" && !result.hasLength) return 411;
    if (result.method != "POST" && contentLength != 0) return 400;
    if (input.size() < headerSize + contentLength) return 0;
    if (input.size() != headerSize + contentLength) return 400;
    result.body = input.substr(headerSize);
    request = result;
    return 200;
}

bool portalHost(string_view host) {
    return host == kPortalHost || host == "192.168.4.1:80";
}

bool sameOrigin(const Request& request) {
    return portalHost(request.host) && (request.origin.empty() || request.origin == kPortalOrigin) &&
           (request.fetchSite.empty() || request.fetchSite == "same-origin");
}

bool authorizedPost(const Request& request, string_view csrf) {
    if (!sameOrigin(request) || request.origin != kPortalOrigin || csrf.empty() ||
        request.token.size() != csrf.size()) return false;
    unsigned difference = 0;
    for (size_t i = 0; i < csrf.size(); ++i) difference |= request.token[i] ^ csrf[i];
    return difference == 0;
}

bool readForm(string_view body, Credentials& credentials) {
    unsigned fields = 0;
    while (!body.empty()) {
        const auto amp = body.find('&');
        const auto pair = body.substr(0, amp);
        const auto equals = pair.find('=');
        if (equals == string_view::npos) return false;
        const auto key = pair.substr(0, equals);
        const auto value = pair.substr(equals + 1);
        unsigned field = 0;
        if (key == "ssid" && !(fields & 1) && decodeForm(value, credentials.ssid)) field = 1;
        if (key == "password" && !(fields & 2) && decodeForm(value, credentials.password)) field = 2;
        if (key == "security" && !(fields & 4) && readSecurity(value, credentials.security)) field = 4;
        if (key == "hidden" && !(fields & 8) && (value == "0" || value == "1")) {
            credentials.hidden = value == "1";
            field = 8;
        }
        if (!field) return false;
        fields |= field;
        if (amp == string_view::npos) break;
        body.remove_prefix(amp + 1);
        if (body.empty()) return false;
    }
    return fields == 15 && validSsid(credentials.ssid) &&
           validPassword(credentials.password, credentials.security);
}

size_t dnsResponse(uint8_t* packet, size_t length, size_t capacity) {
    if (length < 17 || length > 512 || length > capacity || (packet[2] & 0xf8) ||
        packet[4] != 0 || packet[5] != 1 || packet[6] || packet[7] || packet[8] || packet[9]) {
        return 0;
    }
    size_t offset = 12;
    while (offset < length && packet[offset]) {
        const size_t label = packet[offset++];
        if (label > 63 || label > length - offset) return 0;
        offset += label;
    }
    if (offset >= length || length - offset < 5 || offset - 12 > 253) return 0;
    ++offset;
    const unsigned type = (packet[offset] << 8) | packet[offset + 1];
    if (packet[offset + 2] || packet[offset + 3] != 1) return 0;
    offset += 4;
    const bool answer = type == 1 || type == 255;
    packet[2] = 0x84 | (packet[2] & 1);
    packet[3] = 0;
    packet[7] = answer ? 1 : 0;
    packet[10] = packet[11] = 0;
    constexpr uint8_t record[] = {
        0xc0, 0x0c, 0, 1, 0, 1, 0, 0, 0, 0, 0, 4, 192, 168, 4, 1
    };
    if (answer) {
        if (sizeof(record) > capacity - offset) return 0;
        memcpy(packet + offset, record, sizeof(record));
        offset += sizeof(record);
    }
    return offset;
}

}  // namespace printbox
