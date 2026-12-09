#include "text.hpp"

#include <cstdio>
#include <limits>

namespace printbox {

int hexDigit(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

bool validUtf8(string_view text, bool printable) {
    size_t i = 0;
    while (i < text.size()) {
        const auto lead = static_cast<uint8_t>(text[i++]);
        uint32_t value = lead;
        unsigned count = 0;
        uint32_t minimum = 0;
        if (lead >= 0xc2 && lead <= 0xdf) {
            value = lead & 0x1f;
            count = 1;
            minimum = 0x80;
        } else if (lead >= 0xe0 && lead <= 0xef) {
            value = lead & 0x0f;
            count = 2;
            minimum = 0x800;
        } else if (lead >= 0xf0 && lead <= 0xf4) {
            value = lead & 0x07;
            count = 3;
            minimum = 0x10000;
        } else if (lead >= 0x80) {
            return false;
        }
        if (count > text.size() - i) return false;
        for (unsigned n = 0; n < count; ++n) {
            const auto byte = static_cast<uint8_t>(text[i++]);
            if ((byte & 0xc0) != 0x80) return false;
            value = (value << 6) | (byte & 0x3f);
        }
        if (value < minimum || value > 0x10ffff || (value >= 0xd800 && value <= 0xdfff)) {
            return false;
        }
        if (printable && (value <= 0x1f || (value >= 0x7f && value <= 0x9f) ||
                          (value >= 0x2028 && value <= 0x202e) ||
                          (value >= 0x2066 && value <= 0x2069) || value == 0xfeff)) {
            return false;
        }
    }
    return true;
}

bool validId(string_view text) {
    if (text.empty() || text.size() > 64) return false;
    for (char c : text) {
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
              (c >= '0' && c <= '9') || c == '-' || c == '_')) return false;
    }
    return true;
}

bool unsignedNumber(string_view text, uint64_t& value) {
    if (text.empty()) return false;
    value = 0;
    for (char c : text) {
        if (c < '0' || c > '9') return false;
        const auto digit = static_cast<unsigned>(c - '0');
        if (value > (std::numeric_limits<uint64_t>::max() - digit) / 10) return false;
        value = 10 * value + digit;
    }
    return true;
}

void Writer::add(string_view text) {
    if (!ok_ || text.empty()) return;
    if (text.size() > capacity_ - used_) {
        ok_ = false;
        return;
    }
    memcpy(data_ + used_, text.data(), text.size());
    used_ += text.size();
}

void Writer::quoted(string_view text) {
    static constexpr char digits[] = "0123456789abcdef";
    add("\"");
    for (char c : text) {
        unsigned byte = static_cast<unsigned char>(c);
        if (c == '"' || c == '\\') {
            const char escaped[] = {'\\', c};
            add({escaped, sizeof(escaped)});
        } else if (byte < 0x20) {
            const char escaped[] = {'\\', 'u', '0', '0', digits[byte >> 4], digits[byte & 15]};
            add({escaped, sizeof(escaped)});
        } else {
            add({&c, 1});
        }
    }
    add("\"");
}

void Writer::number(int value) {
    char buffer[16];
    snprintf(buffer, sizeof(buffer), "%d", value);
    add(buffer);
}

}  // namespace printbox
