// Binary STL is packed and unaligned. Decode little-endian floats without
// an FPU. Coordinates round to integer world units in [-63,63].
typedef const volatile uint8_t *Bytes;
static unsigned word(Bytes p) {
  return p[0] | (p[1] << 8) | (p[2] << 16) | ((unsigned)p[3] << 24);
}
static int coord(Bytes p) {
  unsigned bits = word(p), e = (bits >> 23) & 255;
  if (e < 126)
    return 0;
  if (e > 132)
    return 64;
  unsigned x = ((bits & 0x7fffff) | 0x800000) + (1u << (149 - e));
  int n = (int)(x >> (150 - e));
  return bits >> 31 ? -n : n;
}
// Cache integer positions once at load, nine bytes per triangle.
static int validate(Bytes data, unsigned n, volatile int8_t *positions) {
  if (n < 8704)
    return 0;
  for (unsigned i = 512; i < 8704; i++)
    if (data[i] > 63)
      return 0;
  unsigned count = word(data + 12);
  if (!count || count > 16)
    return 0;
  unsigned offset = 512 + 8192;
  for (unsigned m = 0; m < count; m++) {
    Bytes entry = data + 16 + m * 24;
    unsigned size = word(entry + 4);
    if (word(entry) != offset || size < 84 || size > n - offset ||
        word(entry + 8) >= 8)
      return 0;
    Bytes mesh = data + offset;
    unsigned num = word(mesh + 80);
    if (!num || num > (size - 84) / 50 || num * 50 + 84 != size)
      return 0;
    for (unsigned i = 0; i < num; i++)
      for (int j = 0; j < 9; j++) {
        int k = coord(mesh + 96 + i * 50 + j * 4);
        if (k < -63 || k > 63)
          return 0;
        *positions++ = k;
      }
    offset += size;
  }
  return n - offset < 512;
}
typedef struct {
  int x, y, z, s, t, d, u, v;
} Vertex;
static int min2(int a, int b) { return a < b ? a : b; }
static int max2(int a, int b) { return a > b ? a : b; }
static int mag(int a) { return a < 0 ? -a : a; }
// One SDRAM slot per view. The maximum scene contains fewer than
// 5,100 facets. Each projected command is 80 bytes, well under 512 KiB/view.
typedef volatile uint32_t *Command;
#ifdef PIPE
// This variant builds the six planes on the stack before emitting
// volatile SDRAM commands. Allow scalar replacement of temporary words.
typedef uint32_t *PlaneBuffer;
#else
typedef Command PlaneBuffer;
#endif
static void plane(PlaneBuffer cmd, int i, int base, int dx, int dy, int left) {
#ifdef FAST
  // Preserve rounding. Move the evaluated origin back only after computing
  // the original gradients. Full edge tests reject extra bank padding.
  base -= (left & 3) * dx;
#else
  (void)left;
#endif
  cmd[2 + i * 3] = base;
  cmd[3 + i * 3] = dx;
  cmd[4 + i * 3] = dy;
}
#ifndef TRACE_GPU
static void wait_gpu(void) {
  while (GPU[0] & 1) {
  }
}
#ifndef FAST
static void launch(unsigned flags) { GPU[0] = flags; }
#endif
#endif
#ifndef FAST
static void submit(Command cmd) {
  wait_gpu();
  GPU[1] = cmd[1];
#pragma GCC unroll 18
  for (int i = 0; i < 18; i++)
    GPU[8 + i] = cmd[2 + i];
  launch(cmd[0]);
}
#endif

// Choose planar UVs on the dominant world face. For static meshes
// the pipe profile does this once during scene validation and upload.
static inline __attribute__((always_inline)) int material(Vertex *p) {
  int ax = p[1].x - p[0].x, ay = p[1].y - p[0].y, az = p[1].z - p[0].z;
  int bx = p[2].x - p[0].x, by = p[2].y - p[0].y, bz = p[2].z - p[0].z;
  int nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx;
  int top = mag(nz) >= max2(mag(nx), mag(ny)), side = mag(nx) > mag(ny);
  int light = top ? 3 : (side ? 1 : 2);

  for (int i = 0; i < 3; i++) {
    p[i].u = 2 * ((top || !side) ? p[i].x : p[i].y);
    p[i].v = 2 * (top ? p[i].y : -p[i].z);
  }
  return light;
}

#ifdef WIDE
#ifdef PIPE
#include "pipe_bins.h"
#else
#include "wide.h"
#endif
#if defined(PIPE) && defined(__GNUC__)
static inline __attribute__((always_inline))
#else
static
#endif
unsigned draw(Vertex *p, unsigned page, Batch *batch) {
  uint32_t cmd[20];
  enum { xmax = 1023, ymax = 599 };
#else
static unsigned draw(Vertex *p, unsigned page, Command cmd) {
  enum { xmax = 127, ymax = 127 };
#endif
  int l = xmax, r = 0, t = ymax, b = 0;
  for (int i = 0; i < 3; i++) {
    l = min2(l, p[i].s);
    r = max2(r, p[i].s);
    t = min2(t, p[i].t);
    b = max2(b, p[i].t);
  }
  l = max2(l, 0);
  r = min2(xmax, r);
  t = max2(t, 0);
  b = min2(ymax, b);
  int area = (p[1].s - p[0].s) * (p[2].t - p[0].t) -
             (p[2].s - p[0].s) * (p[1].t - p[0].t);
  // Bit 7 of page marks a facet of a closed solid: skip its back.
  if (!area || l > r || t > b || (area > 0 && (page & 128)))
    return 0;
  page &= 127;
  int sign = area < 0 ? -1 : 1;
#ifdef PIPE
  int light = page >> 3;
  page &= 7;
#else
  int light = material(p);
#endif
  int ex[3], ey[3], ev[3];
  for (int i = 0; i < 3; i++) {
    Vertex *a = p + (i + 1) % 3, *c = p + (i + 2) % 3;
    ex[i] = sign * (a->t - c->t);
    ey[i] = sign * (c->s - a->s);
    ev[i] = ex[i] * (l - a->s) + ey[i] * (t - a->t);
  }
#ifdef WIDE
  if (batch->dsp)
    for (int i = 0; i < 3; i++) {
      SETUP[i] = (ex[i] & 4095) | ((ey[i] & 4095) << 12);
      SETUP[i + 3] = ev[i];
      SETUP[i + 6] = p[i].d | ((unsigned)(uint8_t)p[i].u << 8) |
                     ((unsigned)(uint8_t)p[i].v << 16);
    }
#else
  cmd[1] = l | (t << 8) | (r << 16) | (b << 24);
#endif
  for (int i = 0; i < 3; i++)
    plane(cmd, i, ev[i], ex[i], ey[i], l);
  for (int j = 0; j < 3; j++) {
    int dx = 0, dy = 0, base = 0;
#ifdef WIDE
    if (batch->dsp) {
      dx = (int)SETUP[3 * j];
      dy = (int)SETUP[3 * j + 1];
      base = (int)SETUP[3 * j + 2];
    } else
#endif
    for (int i = 0; i < 3; i++) {
      int f = j == 0 ? p[i].d : j == 1 ? p[i].u : p[i].v;
      dx += ex[i] * f;
      dy += ey[i] * f;
      base += ev[i] * f;
    }
    // Divide before shifting large terms to avoid signed overflow.
    int size = mag(area);
#ifdef PIPE
    // Common case fits the whole numerator. Keep exact truncation for
    // either sign, falling back to the split expression on large faces.
    int q = (unsigned)base + 8388608u < 16777216u
                ? (base * 256) / size
                : (base / size) * 256 + (base % size) * 256 / size;
#else
    int q = (base / size) * 256 + (base % size) * 256 / size;
#endif
    plane(cmd, 3 + j, q, dx * 256 / size, dy * 256 / size, l);
  }
  cmd[0] = page | (light << 3);
#ifdef WIDE
  distribute(batch, cmd, l, r, t, b);
#endif
#ifndef FAST
  submit(cmd);
#endif
  return 1;
}
// Reserve the larger optimization budget for the hot setup loop.
// Keep the firmware freestanding (no compiler-generated memset).
#if defined(PIPE) && defined(__GNUC__) && !defined(__clang__)
__attribute__((optimize("O3","no-tree-loop-distribute-patterns"), noinline))
#endif
static unsigned render(Bytes data, const volatile int8_t *positions,
#ifdef WIDE
                       unsigned view, Batch *batch) {
#ifdef PIPE
  init_bins(batch);
#else
  for (int i = 0; i < TILES; i++)
    batch->counts[i] = 0;
  batch->overflow = 0;
#endif
#else
                       unsigned view, Command list, unsigned *cached) {
#endif
  static const int sin8[] = {0, 181, 256, 181, 0, -181, -256, -181};
  int a = sin8[(view + 2) & 7], b = sin8[view];
  unsigned draws = 0;
#if defined(PIPE) && !defined(TRACE_GPU)
  const volatile uint32_t *packed = ATTRIBUTES;
  (void)positions;
#endif
#if defined(FAST) && !defined(TRACE_GPU)
#ifndef WIDE
  if (*cached) {
    GPU[0] = (view << 16) | *cached;
    wait_gpu();
    return *cached;
  }
#endif
  __asm__ volatile(".option push\n.option arch,+zve32x\n"
                   "vsetivli zero,3,e16,m1,ta,ma\n.option pop" ::
                       : "memory");
#elif !defined(FAST)
  wait_gpu();
  GPU[1] = 0x7f7f0000;
  launch(32);
  if (*cached) {
    for (unsigned i = 0; i < *cached; i++)
      submit(list + 20 * i);
    wait_gpu();
    return *cached;
  }
#endif
  for (unsigned m = 0; m < word(data + 12); m++) {
    Bytes entry = data + 16 + m * 24, mesh = data + word(entry);
    unsigned page = word(entry + 8), n = word(mesh + 80);
    for (unsigned i = 0; i < n; i++) {
      Vertex p[3];
      unsigned single = (mesh[84 + 48 + i * 50] & 1) << 7;
#if defined(FAST) && !defined(TRACE_GPU)
      // VL=3. The two products are bounded by 63*(181+181), so
      // the signed E16 result is exact for all eight camera poses.
#ifdef PIPE
      page = *packed++;
#pragma GCC unroll 3
#endif
      for (int j = 0; j < 3; j++) {
#ifdef PIPE
        unsigned xyz = *packed++, uv = *packed++;
        p[j].x = (int8_t)xyz;
        p[j].y = (int8_t)(xyz >> 8);
        p[j].z = (int8_t)(xyz >> 16);
        p[j].u = (int8_t)uv;
        p[j].v = (int8_t)(uv >> 8);
#else
        p[j].x = positions[0];
        p[j].y = positions[1];
        p[j].z = positions[2];
        positions += 3;
#endif
        __asm__ volatile(
            ".option push\n.option arch,+zve32x\n"
            "vslide1down.vx v1,v1,%0\nvslide1down.vx v2,v2,%1\n.option pop" ::
                "r"(p[j].x),
            "r"(p[j].y)
            : "memory");
      }
      __asm__ volatile(
          ".option push\n.option arch,+zve32x\n"
          "vmv.v.x v3,zero\nvmv.v.x v4,zero\n"
          "vmacc.vx v3,%0,v1\nvmacc.vx v3,%1,v2\n"
          "vmacc.vx v4,%1,v1\nvmacc.vx v4,%2,v2\n.option pop" ::"r"(a),
          "r"(b), "r"(-a)
          : "memory");
      for (int j = 0; j < 3; j++) {
        unsigned vec = GPU[5 + j];
        int z = p[j].z, front = (int16_t)(vec >> 16);
        int horizontal = (int16_t)vec;
#else
      for (int j = 0; j < 3; j++) {
        int x = positions[0], y = positions[1], z = positions[2];
        positions += 3;
        int front = b * x - a * y;
        p[j].x = x;
        p[j].y = y;
        p[j].z = z;
        int horizontal = a * x + b * y;
#endif
#ifdef WIDE
        p[j].s = 512 + ((6 * horizontal + 128) >> 8);
        p[j].t = 366 + ((6 * (front - 444 * z) + 256) >> 9);
#else
        p[j].s = 64 + ((horizontal + 128) >> 8);
        p[j].t = 83 + ((front - 444 * z + 256) >> 9);
#endif
        p[j].d = 128 + ((front * 222 + 32768 * z + 32768) >> 16);
      }
#ifdef WIDE
#if defined(TRACE_GPU) && defined(PIPE)
      draws += draw(p, (page & 7) | (material(p) << 3) | single, batch);
#else
      draws += draw(p, page | single, batch);
#endif
#else
      draws += draw(p, page | single, list + draws * 20);
#endif
    }
  }
#ifndef WIDE
#if defined(FAST) && !defined(TRACE_GPU)
  GPU[0] = (view << 16) | draws;
#endif
  wait_gpu();
  *cached = draws;
#endif
  return draws;
}
