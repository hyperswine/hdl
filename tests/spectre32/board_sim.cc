// Spectre-32 board model: the generated system with SDRAM, a serial host, a microSD
// card in SPI mode, header pins that read back what drives them, and decoders for
// the WS2812 and I2S outputs.
//
//   board-sim [--image FILE] [--send TEXT] [--card FILE] [--until TEXT] [--s2] [--ack]
//             [--clocks N] [--divider N]
//             [--reply TEXT SEND]... [--tohost HEXADDRESS]
// --image preloads SDRAM and sends R once the ROM listens; --send sends its text
// (\xNN escapes) instead; @FILE in --send sends a file. Serial output goes to stdout.
// --reply sends SEND each time the output ends with TEXT.
// --tohost ends the run when the program writes that SDRAM word, as riscv-tests do:
// exit 0 for 1, else the failing test number is printed.
// Exits 0 once the output holds --until, 1 at the clock limit.
#include "system.cc"
#include "../rv32imac/sdram_model.h"
#include <cstdio>
#include <cstring>
#include <deque>
#include <fstream>
#include <iterator>
#include <string>

static std::vector<uint8_t> slurp(const std::string &path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot read " + path);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

struct Card { // SDHC, block addressed
    std::vector<uint8_t> data;
    bool present = false, clk = false, idle = true, app = false;
    int bits = 0, in = 0, polls = 0, writing = -1;
    uint8_t out = 0xff;
    std::vector<uint8_t> frame;
    std::deque<uint8_t> reply;
    unsigned block = 0, reads = 0, writes = 0;
    bool miso(bool cs, bool sck, bool mosi) {
        if (!present) return true;
        if (cs) { clk = sck; bits = 0; frame.clear(); reply.clear(); out = 0xff; return true; }
        if (sck && !clk) { // sample
            in = (in << 1 | mosi) & 255;
            if (++bits == 8) { bits = 0; byte(uint8_t(in)); }
        } else if (!sck && clk) { // shift
            if (bits == 0) { out = 0xff; if (!reply.empty()) { out = reply.front(); reply.pop_front(); } }
            else out = uint8_t(out << 1 | 1);
        }
        clk = sck;
        return out & 128;
    }
    void byte(uint8_t b) {
        if (writing >= 0) {
            if (writing == 0) { if (b == 0xfe) writing = 1; return; }
            if (writing <= 512) data.at(size_t(block) * 512 + size_t(writing) - 1) = b;
            if (++writing == 515) { writing = -1; ++writes; reply.push_back(0xe5); for (int i = 0; i < 20; ++i) reply.push_back(0); }
            return;
        }
        if (frame.empty() && (b & 0xc0) != 0x40) return;
        frame.push_back(b);
        if (frame.size() < 6) return;
        int n = frame[0] & 63;
        unsigned arg = unsigned(frame[1]) << 24 | unsigned(frame[2]) << 16 | unsigned(frame[3]) << 8 | frame[4];
        frame.clear();
        bool acmd = app; app = false;
        auto say = [&](std::initializer_list<int> l) { reply.push_back(0xff); for (int x : l) reply.push_back(uint8_t(x)); };
        auto send = [&](const uint8_t *p, size_t count) { reply.push_back(0xff); reply.push_back(0xfe); reply.insert(reply.end(), p, p + count); reply.push_back(0); reply.push_back(0); };
        uint8_t id[16] = {3, 'S', 'D', 'S', 'I', 'M', '3', '2'};
        uint8_t csd[16] = {0x40};
        csd[9] = uint8_t(data.size() / 512 / 1024 - 1);
        switch (n) {
        case 0: idle = true; polls = 0; say({1}); break;
        case 8: say({1, 0, 0, int(arg >> 8 & 15), int(arg & 255)}); break;
        case 55: app = true; say({idle}); break;
        case 41: if (!acmd) { say({4}); break; } if (++polls > 3) idle = false; say({idle}); break;
        case 58: say({idle, 0xc0, 0xff, 0x80, 0}); break;
        case 9: say({0}); send(csd, 16); break;
        case 10: say({0}); send(id, 16); break;
        case 17: if ((size_t(arg) + 1) * 512 > data.size()) { say({0x40}); break; } ++reads; say({0}); send(&data[size_t(arg) * 512], 512); break;
        case 24: if ((size_t(arg) + 1) * 512 > data.size()) { say({0x40}); break; } block = arg; writing = 0; say({0}); break;
        default: say({4 | idle});
        }
    }
};

int main(int argc, char **argv) {
    std::string image, send, until;
    long limit = 60000000, divider = 868, tohost = -1;
    bool s2 = false;
    std::vector<std::pair<std::string, std::string>> replies;
    Card card;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto next = [&] { if (++i >= argc) throw std::runtime_error(a + " needs a value"); return std::string(argv[i]); };
        if (a == "--image") image = next();
        else if (a == "--send") send = next();
        else if (a == "--card") { card.data = slurp(next()); card.present = true; }
        else if (a == "--until") until = next();
        else if (a == "--clocks") limit = std::stol(next());
        else if (a == "--divider") divider = std::stol(next());
        else if (a == "--tohost") tohost = std::stol(next(), nullptr, 16);
        else if (a == "--s2") s2 = true;
        else if (a == "--reply") { auto t = next(); replies.emplace_back(t, next()); }
        else throw std::runtime_error("unknown option " + a);
    }
    cxxrtl_design::p_system d;
    Sdram ram;
    std::deque<uint8_t> tx;
    if (!image.empty()) {
        auto bytes = slurp(image);
        for (size_t i = 0; i < bytes.size(); ++i) ram.words.at(i / 4) |= uint32_t(bytes[i]) << (8 * (i % 4));
        tx.push_back('R');
    }
    if (send[0] == '@') for (auto b : slurp(send.substr(1))) tx.push_back(b);
    else for (size_t i = 0; i < send.size(); ++i) {
        if (send.compare(i, 2, "\\x") == 0) { tx.push_back(uint8_t(std::stoul(send.substr(i + 2, 2), nullptr, 16))); i += 3; }
        else tx.push_back(uint8_t(send[i]));
    }
    std::string out;
    long rxStart = -1, txStart = -1, cycle = 0, rgbHigh = 0, rgbLow = 0;
    int rxByte = 0, rgbBits = 0, txByte = 0, slot = -1;
    unsigned rgb = 0, sample = 0, frames = 0, nonzero = 0, lastSample = 0;
    bool bclk = false, ws = false, sound = false;
    auto finish = [&](int code) {
        std::fflush(stdout);
        std::fprintf(stderr, "\n[%ld clocks, %u refreshes, card %u reads %u writes, rgb %06x after %d bits, sound %u frames %u nonzero last %08x]\n",
                     cycle, ram.refreshes, card.reads, card.writes, rgb & 0xffffff, rgbBits, frames, nonzero, lastSample);
        return code;
    };
    for (; cycle < limit; ++cycle) {
        d.p_clk.set(false); d.p_rst.set(cycle < 4);
        unsigned enable = d.p_gpio__enable.get<unsigned>(), level = d.p_gpio__out.get<unsigned>();
        d.p_gpio__in.set((level & enable) | (0x0u & ~enable));
        d.p_btn__s1.set(false); d.p_btn__s2.set(s2);
        d.p_sd__miso.set(card.miso(d.p_sd__cs__n.get<bool>(), d.p_sd__clk.get<bool>(), d.p_sd__mosi.get<bool>()));
        // Host to board: idle for one byte between bytes, as a USB bridge may.
        bool line = true;
        if (txStart < 0 && !tx.empty() && cycle > 200000) { txByte = tx.front(); tx.pop_front(); txStart = cycle; }
        if (txStart >= 0) {
            long bit = (cycle - txStart) / divider;
            if (bit == 0) line = false; else if (bit < 9) line = txByte >> (bit - 1) & 1; else if (bit >= 10) txStart = -1;
        }
        d.p_uart__rx.set(line);
        d.step();
        d.p_clk.set(true); d.step(); d.step();
        if (cycle < 4) continue;
        ram.edge(d);
        if (tohost >= 0)
            if (uint32_t v = ram.words.at(size_t(tohost - 0x80000000l) / 4)) {
                if (v != 1) std::printf("test %u failed\n", v >> 1);
                return finish(v != 1);
            }
        bool u = d.p_uart__tx.get<bool>();
        if (rxStart < 0 && !u) { rxStart = cycle; rxByte = 0; }
        if (rxStart >= 0 && (cycle - rxStart) % divider == divider / 2) {
            long bit = (cycle - rxStart) / divider;
            if (bit > 0 && bit < 9) rxByte |= int(u) << (bit - 1);
            if (bit == 9) {
                if (!u) throw std::runtime_error("serial framing error from the board");
                rxStart = -1; out.push_back(char(rxByte)); std::fputc(rxByte, stdout);
                for (auto &r : replies)
                    if (out.size() >= r.first.size() && out.compare(out.size() - r.first.size(), r.first.size(), r.first) == 0)
                        for (char c : r.second) tx.push_back(uint8_t(c));
                if (!until.empty() && out.find(until) != std::string::npos) return finish(0);
            }
        }
        if (d.p_rgb.get<bool>()) { if (rgbLow > 30 * CLOCK_MHZ) rgbBits = 0; ++rgbHigh; rgbLow = 0; }
        else { if (rgbHigh) { rgb = rgb << 1 | (rgbHigh > CLOCK_MHZ * 6 / 10); ++rgbBits; rgbHigh = 0; } ++rgbLow; }
        bool b = d.p_i2s__bclk.get<bool>(), w = d.p_i2s__ws.get<bool>();
        if (!d.p_amp__enable.get<bool>()) { slot = -1; sound = false; }
        else if (b && !bclk) { // the first bit of a channel follows the word select by one clock
            if (slot >= 0) { sample = sample << 1 | unsigned(d.p_i2s__data.get<bool>()); ++slot; }
            if (w != ws || !sound) {
                if (sound && slot >= 16 && !w) { if (slot == 32) { ++frames; nonzero += sample != 0; if (sample) lastSample = sample; } slot = 0; }
                if (!sound && !w) slot = 0;
                sound = true;
            }
            ws = w;
        }
        bclk = b;
    }
    std::fprintf(stderr, "\nstopped at the clock limit\n");
    return finish(until.empty() ? 0 : 1);
}
