#pragma once

#include "text.hpp"

#include <initializer_list>

namespace printbox {

enum class JsonType : uint8_t { Missing, Null, Boolean, Number, String, Object, Array };

// Bounded, in-place JSON parser for the serial receive buffer. Node zero is the
// missing sentinel. Each node's end index skips its entire subtree.
class Json {
public:
    using Index = uint16_t;
    bool parse(char* data, size_t size);
    static constexpr Index root() { return 1; }
    JsonType type(Index i) const { return nodes_[i].type; }
    string_view string(Index i) const;
    bool uintValue(Index i, uint64_t& value) const;
    bool intValue(Index i, int& value) const;
    bool boolValue(Index i, bool& value) const;
    bool onlyFields(Index object, std::initializer_list<string_view> allowed) const;
    Index field(Index object, string_view key) const;
    Index first(Index parent) const { return parent + 1; }
    Index end(Index parent) const { return nodes_[parent].end; }
    Index next(Index i) const { return nodes_[i].end; }

private:
    struct Node {
        string_view key;
        string_view value;
        Index end;
        JsonType type;
    };
    static constexpr Index kNodes = 768;
    Node nodes_[kNodes]{};
    Index count_ = 1;
    char* pos_ = nullptr;
    char* limit_ = nullptr;

    char peek() const { return pos_ == limit_ ? '\0' : *pos_; }
    bool consume(char c);
    void whitespace();
    bool value(string_view key, unsigned depth);
    bool collection(Index index, unsigned depth, bool object);
    bool stringToken(string_view& decoded);
    bool codeUnit(uint32_t& unit);
    bool numberToken();
    bool literal(string_view token);
};

}  // namespace printbox
