// Board boot diagnostic: run the system from reset until the UART reports a byte.
#include "system.cc"
#include "sdram_model.h"
#include <cstdio>
#include <stdexcept>
#include <string>

int main() {
    cxxrtl_design::p_system d;
    Sdram ram;
    constexpr int baudClocks = (CLOCK_MHZ * 1000000 + 57600) / 115200;
    constexpr int firstSample = baudClocks * 3 / 2;
    int start = -1;
    unsigned byte = 0;
    for (int cycle = 0; cycle < 2200000 * (CLOCK_MHZ / 27); ++cycle) {
        d.p_clk.set(false); d.p_rst.set(cycle < 4); d.step();
        d.p_clk.set(true); d.step();
        d.step(); // settle registered pin outputs before the shifted SDR edge
        if (cycle >= 4) ram.edge(d);
        bool tx = d.p_uart__tx.get<bool>();
        if (cycle > 4 && start < 0 && !tx) start = cycle;
        if (start < 0) continue;
        int elapsed = cycle - start;
        if (elapsed >= firstSample && (elapsed - firstSample) % baudClocks == 0) {
            int bit = (elapsed - firstSample) / baudClocks;
            if (bit < 8) byte |= unsigned(tx) << bit;
            else {
                if (!tx || byte != 0x5a || ram.refreshes <= 2)
                    throw std::runtime_error("UART/SDRAM boot diagnostic failed, byte " + std::to_string(byte) + " LED " + std::to_string(d.p_led.get<unsigned>()) + " stop " + std::to_string(tx));
                std::printf("PASS board CXXRTL UART 0x%02x in %d clocks\n", byte, cycle);
                return 0;
            }
        }
    }
    throw std::runtime_error("UART timeout");
}
