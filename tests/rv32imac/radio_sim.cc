// Exercise the real boot ROM, GPIO pins and 8N1 reporter with a fake SX1262.
#include "system.cc"
#include <cstdio>
#include <stdexcept>
#include <string>

static void probe(unsigned reply, bool stuck) {
    cxxrtl_design::p_system d;
    constexpr int baud = (CLOCK_MHZ * 1000000 + 57600) / 115200;
    int reset = -1, release = -1, edges = 0, start = -1;
    unsigned command = 0, byte = 0;
    bool prevClock = false, prevSelect = false, prevData = false, done = false;
    for (int i = 0; i < 4400000; ++i) {
        bool busy = stuck || release < 0 || i - release < CLOCK_MHZ * 5000;
        d.p_radio__busy.set(busy);
        d.p_radio__dio1.set(true);
        // Deliberately return a different first byte.
        d.p_radio__miso.set(bool(((0xa500 | reply) >> (15 - ((edges - int(prevClock)) % 16))) & 1));
        d.p_clk.set(false); d.p_rst.set(i < 4); d.step();
        d.p_clk.set(true); d.step(); d.step();
        if (i < 4) continue;
        bool clk = d.p_radio__sck.get<bool>(), selected = !d.p_radio__nss.get<bool>();
        bool data = d.p_radio__mosi.get<bool>();
        if (!d.p_radio__nrst.get<bool>() && reset < 0) reset = i;
        if (reset >= 0 && release < 0 && d.p_radio__nrst.get<bool>()) {
            if (i - reset < CLOCK_MHZ * 100) throw std::runtime_error("short reset");
            release = i;
        }
        if ((selected && (busy || done)) || (!selected && clk))
            throw std::runtime_error("bad NSS/SCK");
        if (clk && !prevClock) {
            if (!prevSelect || data != prevData) throw std::runtime_error("MOSI setup");
            command = (command << 1) | data;
            ++edges;
        }
        if (!selected && prevSelect) {
            if (edges != 16 || command != 0xc000 || prevClock)
                throw std::runtime_error("bad GetStatus frame");
            done = true;
        }
        prevClock = clk; prevSelect = selected; prevData = data;
        bool tx = d.p_uart__tx.get<bool>();
        if (start < 0 && !tx) start = i;
        int t = i - start - baud * 3 / 2;
        if (start < 0 || t < 0 || t % baud) continue;
        if (t / baud < 8) byte |= unsigned(tx) << (t / baud);
        else {
            if (!tx || release < 0 || done == stuck || byte != (stuck ? 0xfd : reply ? reply : 0xfe))
                throw std::runtime_error("unexpected UART result " + std::to_string(byte));
            std::printf("PASS GetStatus busy=%d reply=%02x UART=%02x\n", stuck, reply, byte);
            return;
        }
    }
    throw std::runtime_error("UART timeout");
}

int main() {
    probe(0x24, false);
    probe(0, false);
    probe(0, true);
}
