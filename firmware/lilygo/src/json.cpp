#include "json.hpp"

#include <climits>

namespace printbox {
namespace {

bool digit(char c) { return c >= '0' && c <= '9'; }

void encodeUtf8(uint32_t cp, char*& out) {
    if (cp <= 0x7f) {
        *out++ = static_cast<char>(cp);
        return;
    }
    if (cp > 0xffff) {
        *out++ = static_cast<char>(0xf0 | (cp >> 18));
        *out++ = static_cast<char>(0x80 | ((cp >> 12) & 0x3f));
    } else if (cp > 0x7ff) {
        *out++ = static_cast<char>(0xe0 | (cp >> 12));
    }
    if (cp > 0x7ff) {
        *out++ = static_cast<char>(0x80 | ((cp >> 6) & 0x3f));
    } else {
        *out++ = static_cast<char>(0xc0 | (cp >> 6));
    }
    *out++ = static_cast<char>(0x80 | (cp & 0x3f));
}

}  // namespace

bool Json::parse(char* data, size_t size) {
    if (!validUtf8({data, size})) return false;
    count_ = 1;
    pos_ = data;
    limit_ = data + size;
    if (!value({}, 0)) return false;
    whitespace();
    return pos_ == limit_;
}

bool Json::consume(char c) {
    if (peek() != c) return false;
    ++pos_;
    return true;
}

void Json::whitespace() {
    while (peek() == ' ' || peek() == '\r' || peek() == '\t' || peek() == '\n') ++pos_;
}

bool Json::value(string_view key, unsigned depth) {
    if (depth > 8 || count_ == kNodes) return false;
    whitespace();
    Index i = count_++;
    Node& node = nodes_[i];
    node = {key, {}, 0, JsonType::Missing};
    const char* start = pos_;
    switch (peek()) {
        case '{':
        case '[': {
            const bool object = *pos_++ == '{';
            node.type = object ? JsonType::Object : JsonType::Array;
            if (!collection(i, depth, object)) return false;
            break;
        }
        case '"':
            node.type = JsonType::String;
            if (!stringToken(node.value)) return false;
            break;
        case 't':
        case 'f':
            node.type = JsonType::Boolean;
            if (!literal(peek() == 't' ? "true" : "false")) return false;
            node.value = {start, static_cast<size_t>(pos_ - start)};
            break;
        case 'n':
            node.type = JsonType::Null;
            if (!literal("null")) return false;
            break;
        default:
            node.type = JsonType::Number;
            if (!numberToken()) return false;
            node.value = {start, static_cast<size_t>(pos_ - start)};
            break;
    }
    node.end = count_;
    return true;
}

bool Json::collection(Index index, unsigned depth, bool object) {
    const char close = object ? '}' : ']';
    whitespace();
    if (consume(close)) return true;
    do {
        string_view key;
        if (object) {
            whitespace();
            if (!stringToken(key)) return false;
            for (Index sibling = first(index); sibling < count_; sibling = next(sibling)) {
                if (nodes_[sibling].key == key) return false;
            }
            whitespace();
            if (!consume(':')) return false;
        }
        if (!value(key, depth + 1)) return false;
        whitespace();
        if (consume(close)) return true;
    } while (consume(','));
    return false;
}

bool Json::stringToken(string_view& decoded) {
    if (!consume('"')) return false;
    char* const start = pos_;
    char* out = start;
    while (pos_ != limit_) {
        const char c = *pos_++;
        if (c == '"') {
            decoded = {start, static_cast<size_t>(out - start)};
            return true;
        }
        if (static_cast<unsigned char>(c) < 0x20) return false;
        if (c != '\\') {
            *out++ = c;
            continue;
        }
        if (pos_ == limit_) return false;
        switch (*pos_++) {
            case '"': *out++ = '"'; break;
            case '\\': *out++ = '\\'; break;
            case '/': *out++ = '/'; break;
            case 'b': *out++ = '\b'; break;
            case 'f': *out++ = '\f'; break;
            case 'n': *out++ = '\n'; break;
            case 'r': *out++ = '\r'; break;
            case 't': *out++ = '\t'; break;
            case 'u': {
                uint32_t cp;
                if (!codeUnit(cp)) return false;
                if (cp >= 0xd800 && cp <= 0xdbff) {
                    uint32_t low;
                    if (!consume('\\') || !consume('u') || !codeUnit(low) ||
                        low < 0xdc00 || low > 0xdfff) return false;
                    cp = 0x10000 + ((cp - 0xd800) << 10) + low - 0xdc00;
                } else if (cp >= 0xdc00 && cp <= 0xdfff) {
                    return false;
                }
                encodeUtf8(cp, out);
                break;
            }
            default: return false;
        }
    }
    return false;
}

bool Json::codeUnit(uint32_t& unit) {
    if (limit_ - pos_ < 4) return false;
    unit = 0;
    for (unsigned i = 0; i < 4; ++i) {
        const int value = hexDigit(*pos_++);
        if (value < 0) return false;
        unit = (unit << 4) | static_cast<unsigned>(value);
    }
    return true;
}

bool Json::numberToken() {
    consume('-');
    if (!consume('0')) {
        if (!digit(peek())) return false;
        while (digit(peek())) ++pos_;
    }
    if (consume('.')) {
        if (!digit(peek())) return false;
        while (digit(peek())) ++pos_;
    }
    if (consume('e') || consume('E')) {
        if (!consume('+')) consume('-');
        if (!digit(peek())) return false;
        while (digit(peek())) ++pos_;
    }
    return true;
}

bool Json::literal(string_view token) {
    if (string_view(pos_, static_cast<size_t>(limit_ - pos_)).substr(0, token.size()) != token) {
        return false;
    }
    pos_ += token.size();
    return true;
}

string_view Json::string(Index i) const {
    return type(i) == JsonType::String ? nodes_[i].value : string_view{};
}

bool Json::uintValue(Index i, uint64_t& value) const {
    return type(i) == JsonType::Number && unsignedNumber(nodes_[i].value, value);
}

bool Json::intValue(Index i, int& value) const {
    if (type(i) != JsonType::Number) return false;
    auto number = nodes_[i].value;
    const bool negative = number.front() == '-';
    if (negative) number.remove_prefix(1);
    uint64_t magnitude;
    if (!unsignedNumber(number, magnitude) || magnitude > uint64_t(INT_MAX) + negative) return false;
    value = static_cast<int>(negative ? -static_cast<int64_t>(magnitude) : static_cast<int64_t>(magnitude));
    return true;
}

bool Json::boolValue(Index i, bool& value) const {
    if (type(i) != JsonType::Boolean) return false;
    value = nodes_[i].value == "true";
    return true;
}

bool Json::onlyFields(Index object, std::initializer_list<string_view> allowed) const {
    if (type(object) != JsonType::Object) return false;
    for (Index i = first(object); i < end(object); i = next(i)) {
        bool found = false;
        for (auto key : allowed) {
            if (nodes_[i].key == key) {
                found = true;
                break;
            }
        }
        if (!found) return false;
    }
    return true;
}

Json::Index Json::field(Index object, string_view key) const {
    if (type(object) != JsonType::Object) return 0;
    for (Index i = first(object); i < end(object); i = next(i)) {
        if (nodes_[i].key == key) return i;
    }
    return 0;
}

}  // namespace printbox
