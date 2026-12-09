#pragma once
#include <cmath>
#include <vector>
struct P { double x, y; };
enum Shape { CIRCLE, BOX, ELLIPSE, TRI, RING };
struct Mask { Shape s; double a, b, c; };
inline double dist2(const P& p, const P& q) { double dx = p.x - q.x, dy = p.y - q.y; return dx * dx + dy * dy; }
inline bool in_mask(const Mask& m, const P& d) {
  switch (m.s) {
    case CIRCLE: return d.x * d.x + d.y * d.y <= m.a;
    case BOX: return std::abs(d.x) <= m.a && std::abs(d.y) <= m.b;
    case ELLIPSE: return d.x * d.x / m.a + d.y * d.y / m.b <= 1.0;
    case TRI: return d.y >= 0 && d.x >= 0 && d.x + d.y <= m.c;
    default: { double r = d.x * d.x + d.y * d.y; return r <= m.a && r >= m.c; }
    case 99: return d.y >= 0 && d.x >= 0 && d.x + d.y <= m.c;
  }
}
long count_pairs(const std::vector<P>& src, const std::vector<P>& tgt, const Mask& m, double* wsum);
