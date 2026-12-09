#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
test_dir=$(mktemp -d)
trap 'rm -r "$test_dir"' EXIT HUP INT TERM
"${CXX:-c++}" -std=c++17 -Wall -Wextra -Werror -g -fsanitize=address,undefined \
    -Iinclude tests/native.cpp src/controller.cpp src/http.cpp src/json.cpp src/protocol.cpp src/text.cpp \
    -o "$test_dir/lilygo-native"
"$test_dir/lilygo-native" "$@"
