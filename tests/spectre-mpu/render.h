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
// This variant builds the six planes on the stack before emitting
// volatile SDRAM commands. Allow scalar replacement of temporary words.
typedef uint32_t *PlaneBuffer;
static void plane(PlaneBuffer cmd, int i, int base, int dx, int dy, int left) {
  // Preserve rounding. Move the evaluated origin back only after computing
  // the original gradients. Full edge tests reject extra bank padding.
  base -= (left & 3) * dx;
  cmd[2 + i * 3] = base;
  cmd[3 + i * 3] = dx;
  cmd[4 + i * 3] = dy;
}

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

#include "pipe_bins.h"
static unsigned draw(Vertex *p, unsigned page, Batch *batch) {
  uint32_t cmd[20];
  enum { xmax = 1023, ymax = 599 };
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
  int light = page >> 3;
  page &= 7;
  int ex[3], ey[3], ev[3];
  for (int i = 0; i < 3; i++) {
    Vertex *a = p + (i + 1) % 3, *c = p + (i + 2) % 3;
    ex[i] = sign * (a->t - c->t);
    ey[i] = sign * (c->s - a->s);
    ev[i] = ex[i] * (l - a->s) + ey[i] * (t - a->t);
  }
  for (int i = 0; i < 3; i++)
    plane(cmd, i, ev[i], ex[i], ey[i], l);
  for (int j = 0; j < 3; j++) {
    int dx = 0, dy = 0, base = 0;
    for (int i = 0; i < 3; i++) {
      int f = j == 0 ? p[i].d : j == 1 ? p[i].u : p[i].v;
      dx += ex[i] * f;
      dy += ey[i] * f;
      base += ev[i] * f;
    }
    // Divide before shifting large terms to avoid signed overflow.
    int size = mag(area);
    // Common case fits the whole numerator. Keep exact truncation for
    // either sign, falling back to the split expression on large faces.
    int q = (unsigned)base + 8388608u < 16777216u
                ? (base * 256) / size
                : (base / size) * 256 + (base % size) * 256 / size;
    plane(cmd, 3 + j, q, dx * 256 / size, dy * 256 / size, l);
  }
  cmd[0] = page | (light << 3);
  distribute(batch, cmd, l, r, t, b);
  return 1;
}
static unsigned render(Bytes data, const volatile int8_t *positions,
                       unsigned view, Batch *batch) {
  init_bins(batch);
  static const int sin8[] = {0, 181, 256, 181, 0, -181, -256, -181};
  int a = sin8[(view + 2) & 7], b = sin8[view];
  unsigned draws = 0;
  for (unsigned m = 0; m < word(data + 12); m++) {
    Bytes entry = data + 16 + m * 24, mesh = data + word(entry);
    unsigned page = word(entry + 8), n = word(mesh + 80);
    for (unsigned i = 0; i < n; i++) {
      Vertex p[3];
      unsigned single = (mesh[84 + 48 + i * 50] & 1) << 7;
      for (int j = 0; j < 3; j++) {
        int x = positions[0], y = positions[1], z = positions[2];
        positions += 3;
        int front = b * x - a * y;
        p[j].x = x;
        p[j].y = y;
        p[j].z = z;
        int horizontal = a * x + b * y;
        p[j].s = 512 + ((6 * horizontal + 128) >> 8);
        p[j].t = 366 + ((6 * (front - 444 * z) + 256) >> 9);
        p[j].d = 128 + ((front * 222 + 32768 * z + 32768) >> 16);
      }
      draws += draw(p, (page & 7) | (material(p) << 3) | single, batch);
    }
  }
  return draws;
}
