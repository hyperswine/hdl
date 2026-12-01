// Sample the accelerated board UART at the center of each 8N1 bit.
#include "model.cc"
#include <cstdio>

int main() {
    cxxrtl_design::p_demo board;
    constexpr int bit_clocks = 4;
    int start = -1, byte = 0, received = 0;
    for (int cycle = 0; cycle < 100000; ++cycle) {
        board.p_clk.set(false); board.step();
        board.p_clk.set(true); board.step();
        bool tx = board.p_uart__tx.get<bool>();
        if (start < 0) {
            if (!tx && cycle > 2) { start = cycle; byte = 0; }
            continue;
        }
        int elapsed = cycle - start - bit_clocks * 3 / 2;
        if (elapsed < 0 || elapsed % bit_clocks) continue;
        int bit = elapsed / bit_clocks;
        if (bit < 8) byte |= int(tx) << bit;
        else {
            if (!tx) { std::fprintf(stderr, "UART stop bit missing\n"); return 1; }
            std::putchar(byte);
            if (++received == 512) return 0;
            start = -1;
        }
    }
    std::fprintf(stderr, "UART timeout after %d bytes\n", received);
    return 1;
}
