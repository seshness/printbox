#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string_view>

namespace printbox {

using std::string_view;

inline bool elapsed(uint32_t now, uint32_t since, uint32_t duration) {
    return now - since >= duration;
}

inline void erase(void* data, size_t size) {
    auto* bytes = static_cast<volatile unsigned char*>(data);
    while (size--) *bytes++ = 0;
}

template <size_t Size>
void copyText(char (&dest)[Size], string_view source) {
    const size_t size = source.size() < Size ? source.size() : Size - 1;
    if (size) memcpy(dest, source.data(), size);
    dest[size] = 0;
}

int hexDigit(char c);
bool validUtf8(string_view text, bool printable = false);
bool validId(string_view text);
bool unsignedNumber(string_view text, uint64_t& value);

class Writer {
public:
    Writer(char* data, size_t capacity) : data_(data), capacity_(capacity) {}
    void add(string_view text);
    void quoted(string_view text);
    void number(int value);

    size_t size() const { return used_; }
    bool ok() const { return ok_; }

private:
    char* data_;
    size_t capacity_;
    size_t used_ = 0;
    bool ok_ = true;
};

}  // namespace printbox
