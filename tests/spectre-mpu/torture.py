#!/usr/bin/env python3
"""Write a random bare-metal RV32IMAC program for trace_tb.v.

Intent: milestone 2 of docs/2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md asks
that a new processor agree with the multicycle one on dependent ALU chains,
loads feeding their users, split fetches, divides, atomics that fail,
wrong-path faults, interrupts on redirects and code that is replaced. This
writes one program per seed that does those things in a random order, in
SDRAM so that it misses the cache, and that ends by itself. Nothing in it
depends on speed: it reads no device, and a counter it reads is thrown away.

    torture.py SEED BLOCKS OUT
    torture.py predict 0 OUT     the directed program for the branch predictor
    torture.py learnt 0 OUT      the directed program for a table of learnt jumps
    torture.py device 0 OUT      the directed program for interrupts a device
                                 access raises (the bench raises none here)
writes OUT/rom.S (reset stub), OUT/body.S (program at 0x80000000) and
OUT/irq.txt (retirement counts at which the bench raises an interrupt).

Registers the random code never writes: s0 (data base), s1 (address
scratch), s10 (loop count), s11 (where to go on after a fetch fault),
t5 and t6 (the trap handler's).
"""
import random, sys

DATA = 0x80040000          # inside the first 512 KiB, where atomics are allowed
FASTEND = 0x20004000       # one past fast RAM (16 KiB): a fetch there is refused
FREE = [r for r in range(1, 32) if r not in (8, 9, 26, 27, 30, 31)]


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.out = []
        self.label = 0
        self.funcs = 0

    def emit(self, *lines):
        self.out += ['    ' + l for l in lines]

    def new(self):
        self.label += 1
        return f'.L{self.label}'

    def reg(self, zero=0.05):
        return 'x0' if self.r.random() < zero else f'x{self.r.choice(FREE)}'

    def dst(self):
        return self.reg(0.03)

    def imm(self):
        return self.r.choice([self.r.randint(-2048, 2047), self.r.randint(-8, 8), 0, 1, -1, 2047, -2048])

    def simple(self, n=1):
        """Instructions that cannot trap or leave the block."""
        for _ in range(n):
            k = self.r.random()
            if k < 0.30:
                op = self.r.choice(['add', 'sub', 'sll', 'slt', 'sltu', 'xor', 'srl', 'sra', 'or', 'and'])
                self.emit(f'{op} {self.dst()}, {self.reg()}, {self.reg()}')
            elif k < 0.52:
                op = self.r.choice(['addi', 'slti', 'sltiu', 'xori', 'ori', 'andi'])
                self.emit(f'{op} {self.dst()}, {self.reg()}, {self.imm()}')
            elif k < 0.60:
                op = self.r.choice(['slli', 'srli', 'srai'])
                self.emit(f'{op} {self.dst()}, {self.reg()}, {self.r.randint(0, 31)}')
            elif k < 0.65:
                self.emit(f'lui {self.dst()}, {self.r.randint(0, 0xfffff)}')
            elif k < 0.68:
                self.emit(f'auipc {self.dst()}, {self.r.randint(0, 0xfffff)}')
            elif k < 0.76:
                op = self.r.choice(['mul', 'mulh', 'mulhsu', 'mulhu', 'div', 'divu', 'rem', 'remu'])
                self.emit(f'{op} {self.dst()}, {self.reg()}, {self.reg(0.15)}')
            elif k < 0.89:
                op, step = self.r.choice([('lb', 1), ('lbu', 1), ('lh', 2), ('lhu', 2), ('lw', 4)])
                self.emit(f'{op} {self.dst()}, {self.r.randrange(0, 2044 // step) * step}(s0)')
            else:
                op, step = self.r.choice([('sb', 1), ('sh', 2), ('sw', 4)])
                self.emit(f'{op} {self.reg()}, {self.r.randrange(0, 2044 // step) * step}(s0)')

    def chain(self):
        """Each instruction uses the one before: results, then a loaded value."""
        a = self.dst()
        for _ in range(self.r.randint(2, 6)):
            b = self.dst()
            self.emit(f'{self.r.choice(["add", "xor", "sub", "or"])} {b}, {a}, {self.reg()}')
            a = b
        off = self.r.randrange(0, 511) * 4
        self.emit(f'sw {a}, {off}(s0)', f'lw {a}, {off}(s0)', f'addi {self.dst()}, {a}, {self.imm()}')
        self.emit(f'beq {a}, {self.reg()}, 1f', f'addi {self.dst()}, {a}, 1', '1:')

    def branch(self):
        end = self.new()
        op = self.r.choice(['beq', 'bne', 'blt', 'bge', 'bltu', 'bgeu'])
        same = self.reg()
        other = same if self.r.random() < 0.3 else self.reg()
        self.emit(f'{op} {same}, {other}, {end}')
        self.simple(self.r.randint(1, 4))
        self.out.append(f'{end}:')

    def loop(self):
        top = self.new()
        self.emit(f'li s10, {self.r.randint(1, 6)}')
        self.out.append(f'{top}:')
        self.simple(self.r.randint(1, 5))
        if self.r.random() < 0.4:
            self.branch()
        self.emit('addi s10, s10, -1', f'bnez s10, {top}')

    def jump(self):
        end = self.new()
        k = self.r.random()
        if k < 0.4:
            self.emit(f'jal {self.r.choice(["x0", "x1", "x5"])}, {end}')
        elif k < 0.8:
            self.emit(f'la s1, {end}', f'jalr {self.r.choice(["x0", "x1", "x7"])}, 0(s1)')
        else:
            self.emit(f'jal ra, func{self.r.randrange(4)}', f'j {end}')
        # Never run: words the wrong path may fetch.
        self.emit(self.r.choice(['.word 0xffffffff', '.2byte 0', 'ebreak', 'lw x5, 0(x0)', 'wfi']))
        self.out.append(f'{end}:')

    def atomic(self):
        off = self.r.randrange(0, 511) * 4
        self.emit(f'addi s1, s0, {off}')
        k = self.r.random()
        if k < 0.5:
            op = self.r.choice(['amoswap', 'amoadd', 'amoxor', 'amoand', 'amoor', 'amomin', 'amomax', 'amominu', 'amomaxu'])
            self.emit(f'{op}.w {self.dst()}, {self.reg()}, (s1)')
        elif k < 0.8:
            self.emit(f'lr.w {self.dst()}, (s1)')
            if self.r.random() < 0.3:
                self.emit(f'sw {self.reg()}, {self.r.randrange(0, 511) * 4}(s0)')     # the reservation is lost
            if self.r.random() < 0.3:
                self.emit('addi s1, s1, 4')                                         # another address: fails
            self.emit(f'sc.w {self.dst()}, {self.reg()}, (s1)')
        else:
            self.emit(f'sc.w {self.dst()}, {self.reg()}, (s1)')                     # no reservation

    def csr(self):
        k = self.r.random()
        if k < 0.5:
            self.emit(f'{self.r.choice(["csrrw", "csrrs", "csrrc"])} {self.dst()}, mscratch, {self.reg()}')
        elif k < 0.7:
            self.emit(f'csrr {self.dst()}, mepc')
        else:
            d = f'x{self.r.choice(FREE)}'
            self.emit(f'csrr {d}, {self.r.choice(["mcycle", "minstret", "mcycleh"])}', f'li {d}, {self.r.randint(0, 99999)}')

    def trap(self):
        k = self.r.random()
        if k < 0.25:
            self.emit('ecall')
        elif k < 0.45:
            self.emit('ebreak')
        elif k < 0.6:
            self.emit(self.r.choice(['.word 0xffffffff', '.2byte 0', '.word 0x0000007f']))
        elif k < 0.8:
            op, bad = self.r.choice([('lh', 1), ('lw', 2), ('lw', 1), ('sh', 3), ('sw', 2), ('lhu', 1)])
            self.emit(f'{op} {self.dst() if op[0] == "l" else self.reg()}, {self.r.randrange(0, 500) * 4 + bad}(s0)')
        else:
            # A data access nothing answers, and one the fabric refuses to a fetch-only reader.
            self.emit(f'li s1, {self.r.choice([0x30000000, 0x40000000, 0x00200000])}',
                      f'{self.r.choice(["lw x5, 0(s1)", "sw x5, 0(s1)", "lb x6, 1(s1)"])}')

    def rewrite(self):
        """Replace an instruction a few instructions ahead, then run it."""
        rd = self.r.choice(FREE)
        imm = self.r.randint(-2048, 2047) & 0xfff
        new = (imm << 20) | (rd << 15) | (rd << 7) | 0x13             # addi rd, rd, imm
        spot = self.new()
        t = f'x{self.r.choice([r for r in FREE if r != rd])}'
        self.emit(f'la s1, {spot}', f'li {t}, {new}', f'sw {t}, 0(s1)')
        self.simple(self.r.randint(0, 3))
        self.emit('.balign 4', '.option push', '.option norvc')
        self.out.append(f'{spot}:')
        self.emit(f'addi x{rd}, x{rd}, 1', '.option pop')
        if self.r.random() < 0.3:
            self.emit('fence.i')

    def fetchfault(self):
        on = self.new()
        k = self.r.random()
        self.emit(f'la s11, {on}')
        if k < 0.3:
            # A jump to a device, to nothing, and to an odd halfword of nothing.
            self.emit(f'li s1, {self.r.choice([0x10000000, 0x40000000, 0x40000002, 0x0c000000])}', 'jr s1')
        elif k < 0.55:
            # The last word of fast RAM returns: the fetch after it is on the wrong path.
            self.emit(f'li s1, {FASTEND - 8}', 'li t0, 0x00150513', 'sw t0, 0(s1)',      # addi a0,a0,1
                      'li t0, 0x00008067', 'sw t0, 4(s1)', 'jalr ra, 0(s1)')              # ret
        elif k < 0.8:
            # Run off the end of fast RAM.
            self.emit(f'li s1, {FASTEND - 8}', 'li t0, 0x00150513', 'sw t0, 0(s1)', 'sw t0, 4(s1)', 'jr s1')
        else:
            # A long instruction whose second half is past the end.
            self.emit(f'li s1, {FASTEND - 4}', 'li t0, 0x05130001', 'sw t0, 0(s1)', 'jr s1')   # c.nop, then half of an addi
        self.out.append(f'{on}:')

    def block(self):
        k = self.r.random()
        if k < 0.30: self.simple(self.r.randint(1, 6))
        elif k < 0.40: self.chain()
        elif k < 0.52: self.branch()
        elif k < 0.62: self.loop()
        elif k < 0.74: self.jump()
        elif k < 0.80: self.atomic()
        elif k < 0.85: self.csr()
        elif k < 0.91: self.trap()
        elif k < 0.96: self.rewrite()
        else: self.fetchfault()
        if self.r.random() < 0.15:
            self.emit(self.r.choice(['.balign 4', 'c.nop', '.balign 8']))

    def body(self, blocks, directed=False, device=False, jumps=False):
        self.out += ['.option rvc', '.section .text', '.globl _start', '_start:']
        for r in FREE:
            self.emit(f'li x{r}, {self.r.randint(-2**31, 2**31 - 1)}')
        for _ in range(blocks):
            self.block()
        if directed:
            self.out.append(PREDICT)
            # Overflow eight entries, then unwind through compressed returns.
            # Finally replace ra. A taken-direction match must not allow
            # execution of the fall-through store at the old return address.
            for i in range(10):
                self.emit(f'jal ra, nested{i}', 'j returns_done' if i == 0 else f'j unwind{i}')
                self.out.append(f'nested{i}:')
                self.emit(f'mv x{10+i}, ra')
            for i in reversed(range(10)):
                self.out.append(f'unwind{i+1}:')
                self.emit(f'mv ra, x{10+i}', 'c.jr ra')
            self.out.append('returns_done:')
            self.emit('jal ra, replace_ra', 'sw zero, 0(s0)', 'j replacement')
            self.out.append('replace_ra:')
            self.emit('la ra, replacement', '.option norvc', 'jalr zero, 0(ra)', '.option rvc')
            self.out.append('replacement:')
        if device:
            self.out.append(DEVICE)
        if jumps:
            self.out.append(learnt())
        self.emit('li t0, 0x00100000', 'li t1, 0x5555', 'sw t1, 0(t0)', '1: j 1b')
        for f in range(4):
            self.out.append(f'func{f}:')
            for _ in range(self.r.randint(1, 5)):
                # A function keeps the return address.
                while True:
                    mark = len(self.out)
                    self.simple(1)
                    if ' x1,' not in self.out[mark]:
                        break
                    del self.out[mark:]
            self.emit('ret')
        self.out += ['.balign 4', 'handler:',
            '    csrr t5, mcause', '    bltz t5, 9f',              # an interrupt: go on
            '    li t6, 1', '    beq t5, t6, 8f',                  # a fetch fault: go on where s11 says
            '    csrr t5, mepc', '    lhu t6, 0(t5)', '    andi t6, t6, 3', '    addi t5, t5, 2',
            '    addi t6, t6, -3', '    bnez t6, 7f', '    addi t5, t5, 2',
            '7:  csrw mepc, t5', '    mret', '8:  csrw mepc, s11']
        # The device program's interrupts come from the CLINT's software
        # interrupt bit, which the handler has to take away.
        self.out += ['9:  li t5, 0x02000000', '    sw zero, 0(t5)', '    mret'] if device else ['9:  mret']
        self.out += ['.balign 4', '.globl data_image', 'data_image:']
        return '\n'.join(self.out) + '\n'


# Milestone 3's cases: what a table of two-bit counters indexed by bits 6 to
# 1 of the address, and a JAL guessed in decode, must get through unseen.
PREDICT = '''
    # The three-instruction dependency that failed at 72 MHz on compact
    # pipe6 seed 3. Branch forward first so a wrong decision changes the
    # retirement trace. Then check the backward branch on loop exit.
    li a0, 0x2545f491
    li a1, 1
    .balign 4
    c.nop
    c.mv a2, a0
    c.addi a1, -1
    c.bnez a1, 1f
    c.mv a0, a1
1:  li a1, 7
    .balign 4
    c.nop
1:  c.xor a2, a0
    c.addi a1, -1
    c.bnez a1, 1b
    # A taken loop with an exit, long enough to saturate its counter.
    li s10, 200
1:  addi a0, a0, 1
    addi s10, s10, -1
    bnez s10, 1b
    # The same loop entered again and again: the exit is missed each time.
    li a1, 30
2:  li s10, 5
3:  add a0, a0, a1
    addi s10, s10, -1
    bnez s10, 3b
    addi a1, a1, -1
    bnez a1, 2b
    # Alternating outcomes.
    li a1, 100
4:  andi t0, a1, 1
    beqz t0, 5f
    addi a0, a0, 3
5:  addi a1, a1, -1
    bnez a1, 4b
    # Two branches 128 bytes apart share a counter: one always taken, one never.
    li a1, 60
    j 60f
    .balign 128
60: beq x0, x0, 61f
    addi a0, a0, 7
61: j 62f
    .balign 128
62: bne x0, x0, 63f
    addi a0, a0, 9
63: addi a1, a1, -1
    bnez a1, 60b
    # Compressed branches and jumps, and a guessed branch at an odd halfword.
    li a2, 50
    c.nop
70: c.addi a0, 1
    c.addi a2, -1
    c.beqz a2, 71f
    c.j 70b
71: # Calls and returns: the JAL is guessed, the return is not.
    li s10, 40
72: jal ra, func0
    jal t0, 73f
    ebreak
73: addi s10, s10, -1
    bnez s10, 72b
    # Loads, stores, a divide and an atomic inside a loop: the fetch unit
    # is refilled while the instruction before the branch is still busy.
    li s10, 40
74: lw a3, 16(s0)
    add a3, a3, s10
    sw a3, 16(s0)
    div a4, a3, s10
    addi s1, s0, 32
    amoadd.w a5, a4, (s1)
    lw a3, 20(s0)
    bne a3, a4, 75f
    addi a0, a0, 1
75: addi s10, s10, -1
    bnez s10, 74b
    # A branch learned as taken, then replaced by an instruction that is not one.
    li a1, 2
76: li s10, 12
77: addi a0, a0, 1
    addi s10, s10, -1
    .balign 4
    .option push
    .option norvc
78: bnez s10, 77b
    .option pop
    la s1, 78b
    li t0, 0x00150513
    sw t0, 0(s1)
    li s10, 3
    addi a1, a1, -1
    bnez a1, 77b
    # A guessed jump to memory nobody wrote is never followed: the branch
    # before it is taken.
    li a1, 20
80: bnez a1, 81f
    j . + 0x80000
81: addi a1, a1, -1
    bnez a1, 80b
'''


# Step S3 of docs/2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md. A store
# to the CLINT raises the software interrupt. On the multicycle core it is
# taken when that store retires, so the trap's address is the instruction
# after the store. A core in which the next instruction is already under
# way has to take it at the same place, whatever that instruction is.
DEVICE = '''
    li s1, 0x02000000
    li t0, 1
    li a1, 20
90: sw t0, 0(s1)
    addi a0, a0, 1
    addi a0, a0, 2
    add a2, a0, a1
    addi a1, a1, -1
    bnez a1, 90b
    # Behind a load and a product, and in front of a taken branch, a load,
    # a store and a divide.
    li a1, 20
91: lw a3, 16(s0)
    mul a4, a3, a1
    sw t0, 0(s1)
    beq x0, x0, 92f
    addi a0, a0, 5
92: sw t0, 0(s1)
    lw a5, 20(s0)
    sw t0, 0(s1)
    sw a5, 24(s0)
    sw t0, 0(s1)
    div a6, a5, a1
    c.nop
    sw t0, 0(s1)
    c.addi a0, 1
    addi a1, a1, -1
    bnez a1, 91b
    # A read of a device retires where the multicycle core retires it too:
    # the next access comes after it in the trace.
    lw a3, 0(s1)
    lw a4, 16(s0)
    lw a3, 0(s1)
    sw a4, 28(s0)
'''


ROM = '''# Reset stub for a torture program: the handler and the program are in SDRAM.
.section .text
.globl _start
_start:
    lui t0, %%hi(HANDLER)
    addi t0, t0, %%lo(HANDLER)
    csrw mtvec, t0
    li s0, %d
    li t0, 8
    csrw mie, t0
    csrs mstatus, t0
    li t0, 0x80000000
    jr t0
''' % DATA


def jal(offset):
    i = offset & 0x1fffff
    return ((i >> 20) & 1) << 31 | ((i >> 1) & 0x3ff) << 21 | ((i >> 11) & 1) << 20 | ((i >> 12) & 0xff) << 12 | 0x6f


def cj(offset):
    i = offset & 0xfff
    return 0xa001 | ((i >> 11) & 1) << 12 | ((i >> 4) & 1) << 11 | ((i >> 8) & 3) << 9 | ((i >> 10) & 1) << 8 \
        | ((i >> 6) & 1) << 7 | ((i >> 7) & 1) << 6 | ((i >> 1) & 7) << 3 | ((i >> 5) & 1) << 2


def branch(offset, funct):
    i = offset & 0x1fff
    return ((i >> 12) & 1) << 31 | ((i >> 5) & 0x3f) << 25 | funct << 12 | ((i >> 1) & 0xf) << 8 | ((i >> 11) & 1) << 7 | 0x63


def learnt():
    """For a core that learns where jumps go (components/staged-rv32imac: a
    table read at fetch, believed until decode sees the instruction).

    `site` is eight bytes that are run four times, rewritten from far away,
    and run again: a jump, the same jump elsewhere, no jump, a branch taken
    and not, short jumps in either half of the word, and a long instruction
    that starts where a short jump used to end. What the table learnt about
    the old bytes must not be believed about the new ones. Then two jumps
    with the same bits one behind the other and behind a divide, so that a
    second guess comes while the first is still waiting; a word with the
    same short jump in both halves, entered at the lower and at the upper
    one; stores into instructions one to seven words ahead of a store that
    waits behind a divide; and returns behind a divide, to the caller and
    to somewhere else.
    """
    nop, cnop = 0x00000013, 0x0001
    addi = lambda n: n << 20 | 10 << 15 | 10 << 7 | 0x13          # addi a0, a0, n
    pair = lambda low, high: high << 16 | low
    forms = {
        'long':      (jal(16), nop),
        'elsewhere': (jal(24), nop),
        'none':      (addi(2), nop),
        'taken':     (branch(16, 0), nop),                        # beq zero, zero
        'untaken':   (branch(16, 1), nop),                        # bne zero, zero
        'low':       (pair(cj(16), cnop), nop),
        'low2':      (pair(cj(24), cnop), nop),
        'high':      (pair(cnop, cj(14)), nop),
        'high2':     (pair(cnop, cj(22)), nop),
        'straddle':  (pair(cnop, addi(4) & 0xffff), pair(addi(4) >> 16, cnop)),
    }
    order = ['long', 'elsewhere', 'none', 'taken', 'untaken', 'long', 'low', 'low2', 'none', 'low', 'high', 'straddle',
             'high', 'high2', 'straddle', 'untaken', 'taken', 'low', 'long']
    # Aligned while compressed code is still allowed: without it the
    # assembler takes every address for a multiple of four already.
    out = ['    .balign 4', '    .option push', '    .option norvc', '    li a0, 0', '    li t5, 1000003', '    li t6, 7', '    la s1, site']
    for n, form in enumerate(order):
        first, second = forms[form]
        out += [f'    li t0, {first}', f'    li t1, {second}', '    sw t0, 0(s1)', '    sw t1, 4(s1)', '    li t3, 4',
                f'form{n}:', '    jal ra, site', '    addi t3, t3, -1', f'    bnez t3, form{n}']
    # Two guesses at once.
    out += ['    li t3, 6', '    .balign 4', 'twice:', '    div t4, t5, t6', '    addi t1, t1, 1', '    addi t2, t2, 1',
            '    j 1f', '    addi a0, a0, 1', '1:  j 2f', '    addi a0, a0, 2', '2:  addi a0, a0, 64',
            '    addi t3, t3, -1', '    bnez t3, twice']
    # The same short jump in both halves of a word.
    out += ['    li t3, 4', 'lower:', '    jal ra, halves', '    addi t3, t3, -1', '    bnez t3, lower',
            '    li t3, 4', 'upper:', '    jal ra, halves + 2', '    addi t3, t3, -1', '    bnez t3, upper',
            '    jal ra, halves', '    jal ra, halves + 2', '    jal ra, halves', '    jal ra, halves + 2']
    # Stores into words further and further ahead.
    for k in range(1, 8):
        out += [f'    la s1, ahead{k}', f'    li t0, {addi(77)}', '    .balign 4', '    div t4, t5, t6', '    sw t0, 0(s1)']
        out += ['    addi t1, t1, 1'] * k + [f'ahead{k}:', '    addi a0, a0, 1']
    # Returns behind a divide, with none to two instructions between, so
    # that the return waits in each place a decoded instruction can wait.
    # Half of them return to where the call came from; the others have had
    # ra replaced, and a core that keeps a stack of return addresses must
    # not go where its stack says.
    for k in range(6):
        out += [f'    jal ra, callee{k}', '    addi a0, a0, 3', f'    j after{k}', f'callee{k}:']
        if k % 2:
            out += [f'    la ra, other{k}']
        out += ['    div t4, t5, t6'] + ['    addi t1, t1, 1'] * (k // 2) + ['    ret']
        out += [f'other{k}:', '    addi a0, a0, 5', f'after{k}:', '    addi a0, a0, 7']
    out += ['    j learnt_done', '    .balign 64', 'site:', '    .word 0x00000013, 0x00000013',
            '    addi a0, a0, 1', '    ret', '    addi a0, a0, 16', '    ret', '    addi a0, a0, 256', '    ret',
            '    .balign 4', 'halves:', f'    .half {cj(12)}, {cj(12)}', '    addi a0, a0, 1', '    ret',
            '    .half 0x0511', '    addi a0, a0, 32', '    .half 0x8082', '    .balign 64', 'learnt_done:', '    .option pop']
    return '\n'.join(out)


def main(argv):
    device = argv[1] == 'device'
    directed = argv[1] in ('predict', 'learnt') or device
    seed, blocks, out = (0 if directed else int(argv[1])), int(argv[2]), argv[3]
    g = Gen(seed)
    open(f'{out}/body.S', 'w').write(g.body(blocks, argv[1] == 'predict', device, argv[1] == 'learnt'))
    open(f'{out}/rom.S', 'w').write(ROM)
    r = random.Random(seed + 1)
    at, lines = 40, []
    while not device and at < (4000 if directed else blocks * 40):
        lines.append(str(at))
        at += r.choice([1, 2, 3, 5, 17, 60, 150, 400] if not directed else [1, 2, 3, 5, 7, 11, 23, 37, 61])
    open(f'{out}/irq.txt', 'w').write('\n'.join(lines) + '\n')
    words = [f'@{(DATA - 0x80000000) // 4:08x}'] + [f'{r.getrandbits(32):08x}' for _ in range(512)]
    open(f'{out}/data.hex', 'w').write('\n'.join(words) + '\n')


if __name__ == '__main__':
    main(sys.argv)
