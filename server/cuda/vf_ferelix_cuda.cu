// SPDX-License-Identifier: LGPL-2.1-or-later
// Built with FFmpeg's compat/cuda/cuda_runtime.h. One block per scanline.
// Workspace: 8 output words, 256 histogram counters, then one edge count per row.
typedef unsigned char byte;
typedef unsigned int word;

extern "C" __global__ void measure(const byte *y, const byte *u, const byte *v,
                                   int sy, int su, int sv, int width, int height,
                                   byte *previous, int first, int threshold, int black_only,
                                   word *stats)
{
    __attribute__((shared)) word bins[256];
    const int row = blockIdx.x, lane = threadIdx.x;
    const byte *line = y + row * sy;
    word diff = 0, edges = 0, sat = 0, black = 0;
    bins[lane] = 0;
    __asm__ volatile("bar.sync 0;" ::: "memory");
    for (int x = lane; x < width; x += 256) {
        const int value = line[x];
        black += value < threshold;
        if (black_only) continue;
        atomicAdd(&bins[value], 1u);
        if (width == 960 && x && abs(value - line[x - 1]) >= 36) edges++;
        const int offset = row * width + x;
        if (!first) diff += abs(value - previous[offset]);
        previous[offset] = value;
        if (row < height / 2 && x < width / 2) {
            const int a = u[row * su + x] - 128, b = v[row * sv + x] - 128;
            float radius;
            __asm__("sqrt.rn.f32 %0, %1;" : "=f"(radius) : "f"((float)(a*a + b*b)));
            sat += (word)radius;
        }
    }
    __asm__ volatile("bar.sync 0;" ::: "memory");
    if (black) atomicAdd(stats, black);
    if (black_only) return;
    if (bins[lane]) atomicAdd(stats + 8 + lane, bins[lane]);
    if (edges) atomicAdd(stats + 264 + row, edges);
    if (sat) atomicAdd(stats + 5, sat);
    if (diff) atomicAdd(stats + 6, diff);
}

extern "C" __global__ void summarize(word *stats, int width, int height)
{
    const int pixels = width * height;
    // Width is 480 or 960, so percentile ranks are integral.
    int seen = 0;
    for (int i = 0; i < 256; i++) {
        const int count = stats[8+i];
        if (!count) continue;
        if (!seen) stats[1] = i;
        if (seen < pixels / 10) stats[2] = i;
        if (seen < pixels * 9 / 10) stats[3] = i;
        stats[4] = i;
        seen += count;
    }
    if (width != 960 || (stats[0] * 100 / pixels < 60 && stats[2] < 38)) return;
    int lines = 0, quiet = 0, rows = 0;
    for (int i = 0; i < height; i++) {
        if (stats[264+i] >= 12) {
            lines++;
            quiet = 0;
        } else if (++quiet == 2) {
            rows += lines >= 2 && lines <= 25;
            lines = 0;
        }
    }
    stats[7] = rows + (lines >= 2 && lines <= 25);
}
