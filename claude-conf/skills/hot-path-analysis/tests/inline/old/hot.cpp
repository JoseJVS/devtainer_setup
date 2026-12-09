#include "geom.h"
double weight(const P& d) { return std::exp(-std::sqrt(d.x * d.x + d.y * d.y)); }
long count_pairs(const std::vector<P>& src, const std::vector<P>& tgt, const Mask& m, double* wsum) {
  long n = 0; double w = 0;
  for (const P& s : src)
    for (const P& t : tgt) {
      P d{t.x - s.x, t.y - s.y};
      if (in_mask(m, d)) { ++n; w += weight(d); }
    }
  *wsum = w; return n;
}
