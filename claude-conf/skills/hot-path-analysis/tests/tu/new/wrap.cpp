#include "geom.h"
double wrap_delta(double d, double period) {
  if (d > 0.5 * period) return d - period;
  if (d < -0.5 * period) return d + period;
  return d;
}
