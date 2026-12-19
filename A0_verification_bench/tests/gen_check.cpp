// Prints the codes bench_gen.h generates for a plan read from stdin
// (first line: seed; then one SEG line of 20 ints per segment), as
// "k,d0,d1,dropped,period_us" lines. Compared with bench_plan.py by test_gen.py.
#include <cstdio>
#include "../apgi_bench/bench_gen.h"
int main() {
  unsigned long seed; if (scanf("%lu", &seed) != 1) return 1;
  SegSpec plan[BENCH_MAX_SEG]; int n = 0; long v[20];
  while (n < BENCH_MAX_SEG) {
    int got = 0; for (int i = 0; i < 20; i++) got += scanf("%ld", &v[i]);
    if (got != 20) break;
    SegSpec &s = plan[n++];
    s.n = v[0]; s.period_us = v[1]; s.jitter_us = v[2]; s.flags = v[3]; s.drop_every = v[4]; s.drop_len = v[5];
    for (int c = 0; c < 2; c++) { ChanSpec &ch = s.ch[c]; long *p = v + 6 + 7 * c;
      ch.kind = p[0]; ch.a = p[1]; ch.b = p[2]; ch.c = p[3]; ch.d = p[4]; ch.e = p[5]; ch.f = p[6]; }
  }
  ChanGen g[2]; XorShift32 t;
  for (int c = 0; c < 2; c++) g[c].rng.seed(chan_seed((uint32_t)seed, c));
  t.seed(timing_seed((uint32_t)seed));
  unsigned long k = 0;
  for (int si = 0; si < n; si++) {
    for (int c = 0; c < 2; c++) g[c].begin(plan[si].ch[c]);
    uint32_t per = seg_period(plan[si], t);       // the sketch draws the first period at segment start
    for (uint32_t j = 0; j < plan[si].n; j++) {
      int d0 = g[0].next(plan[si].ch[0]), d1 = g[1].next(plan[si].ch[1]);
      printf("%lu,%d,%d,%d,%u\n", k++, d0, d1, seg_drops(plan[si], j) ? 1 : 0, per);
      if (j + 1 < plan[si].n) per = seg_period(plan[si], t);
    }
  }
  return 0;
}
