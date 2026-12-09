#pragma once

#include "portal.hpp"

#include <TFT_eSPI.h>

namespace printbox {

class Display {
public:
    void begin(uint32_t now);
    void wake(uint32_t now);
    void cycle(uint32_t now);
    void update(const Controller& controller, const Portal& portal, uint32_t now,
                bool setupError);
    bool awake() const { return awake_; }

private:
    struct View {
        char lines[6][61]{};
        uint16_t accent = TFT_WHITE;
        char icon = 'i';
        bool setup = false;

        bool equals(const View& other) const;
    };

    TFT_eSPI lcd_;
    TFT_eSprite sprite_{&lcd_};
    bool buffered_ = false;
    bool awake_ = false;
    bool details_ = false;
    bool dirty_ = true;
    uint32_t bootAt_ = 0;
    uint32_t lastInput_ = 0;
    View previous_;

    View view(const Controller& controller, const Portal& portal, uint32_t now,
              bool setupError) const;
    void paint(View& view);
};

}  // namespace printbox
