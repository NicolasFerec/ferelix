// SPDX-License-Identifier: LGPL-2.1-or-later
// Private filter in the standalone Ferelix analyzer. stdout is reserved for its records.
#include "libavutil/hwcontext.h"
#include "libavutil/hwcontext_cuda_internal.h"
#include "libavutil/cuda_check.h"
#include "libavutil/opt.h"
#include "libavutil/timestamp.h"
#include "filters.h"
#include "video.h"
#include "cuda/load_helper.h"

typedef struct {
    const AVClass *class;
    AVCUDADeviceContext *device;
    CUmodule module;
    CUfunction measure, summarize;
    CUdeviceptr stats, previous;
    int first, threshold;
    double pixel;
} Stats;

#define FLAGS (AV_OPT_FLAG_VIDEO_PARAM | AV_OPT_FLAG_FILTERING_PARAM)
static const AVOption ferelix_cuda_options[] = {
    {"threshold", "exclusive luma threshold", offsetof(Stats, threshold), AV_OPT_TYPE_INT, {.i64=32}, 0, 256, FLAGS},
    {"pixel", "blackdetect pixel ratio or -1 for full statistics", offsetof(Stats, pixel), AV_OPT_TYPE_DOUBLE, {.dbl=-1}, -1, 1, FLAGS},
    {NULL}
};
AVFILTER_DEFINE_CLASS(ferelix_cuda);

#define TRY(call) do { ret = FF_CUDA_CHECK_DL(ctx, cu, (call)); if (ret < 0) goto pop; } while (0)
static int configure(AVFilterLink *out)
{
    extern const unsigned char ff_vf_ferelix_cuda_ptx_data[];
    extern const unsigned int ff_vf_ferelix_cuda_ptx_len;
    AVFilterContext *ctx = out->src;
    Stats *s = ctx->priv;
    AVFilterLink *in = ctx->inputs[0];
    AVBufferRef *ref = ff_filter_link(in)->hw_frames_ctx;
    AVHWFramesContext *frames;
    CudaFunctions *cu;
    CUcontext dummy;
    int ret;
    if (!ref || (in->w != 480 && in->w != 960) || in->h <= 0 || in->h > 4096 || in->h % 2)
        return AVERROR(EINVAL);
    frames = (AVHWFramesContext *)ref->data;
    if (frames->sw_format != AV_PIX_FMT_YUV420P) return AVERROR(EINVAL);
    ff_filter_link(out)->hw_frames_ctx = av_buffer_ref(ref);
    if (!ff_filter_link(out)->hw_frames_ctx) return AVERROR(ENOMEM);
    s->device = frames->device_ctx->hwctx;
    cu = s->device->internal->cuda_dl;
    s->first = 1;
    ret = FF_CUDA_CHECK_DL(ctx, cu, cu->cuCtxPushCurrent(s->device->cuda_ctx));
    if (ret < 0) return ret;
    ret = ff_cuda_load_module(ctx, s->device, &s->module, ff_vf_ferelix_cuda_ptx_data, ff_vf_ferelix_cuda_ptx_len);
    if (ret < 0) goto pop;
    TRY(cu->cuModuleGetFunction(&s->measure, s->module, "measure"));
    TRY(cu->cuModuleGetFunction(&s->summarize, s->module, "summarize"));
    TRY(cu->cuMemAlloc(&s->stats, (264 + in->h) * sizeof(unsigned)));
    if (s->pixel < 0) TRY(cu->cuMemAlloc(&s->previous, in->w * in->h));
pop:
    cu->cuCtxPopCurrent(&dummy);
    return ret;
}

static void uninit(AVFilterContext *ctx)
{
    Stats *s = ctx->priv;
    CudaFunctions *cu;
    CUcontext dummy;
    if (!s->device) return;
    cu = s->device->internal->cuda_dl;
    if (cu->cuCtxPushCurrent(s->device->cuda_ctx) != CUDA_SUCCESS) return;
    if (s->previous) cu->cuMemFree(s->previous);
    if (s->stats) cu->cuMemFree(s->stats);
    if (s->module) cu->cuModuleUnload(s->module);
    cu->cuCtxPopCurrent(&dummy);
}

static int analyze(AVFilterLink *in, AVFrame *f)
{
    AVFilterContext *ctx = in->dst;
    Stats *s = ctx->priv;
    CudaFunctions *cu = s->device->internal->cuda_dl;
    CUstream stream = s->device->stream;
    CUcontext dummy;
    int only = s->pixel >= 0, threshold = s->threshold, ret;
    unsigned a[8] = {0};
    void *args[] = { &f->data[0], &f->data[1], &f->data[2],
        &f->linesize[0], &f->linesize[1], &f->linesize[2], &in->w, &in->h,
        &s->previous, &s->first, &threshold, &only, &s->stats };
    void *reduce[] = { &s->stats, &in->w, &in->h };

    if (f->pts == AV_NOPTS_VALUE || f->width != in->w || f->height != in->h) {
        av_frame_free(&f);
        return AVERROR_INVALIDDATA;
    }
    // Match blackdetect's inclusive, range-dependent cutoff.
    if (only) threshold = 1 + (int)(f->color_range == AVCOL_RANGE_JPEG ? s->pixel * 255 : 16 + s->pixel * 219);
    ret = FF_CUDA_CHECK_DL(ctx, cu, cu->cuCtxPushCurrent(s->device->cuda_ctx));
    if (ret < 0) goto fail;
    TRY(cu->cuMemsetD8Async(s->stats, 0, (264 + in->h) * sizeof(unsigned), stream));
    TRY(cu->cuLaunchKernel(s->measure, in->h, 1, 1, 256, 1, 1, 0, stream, args, NULL));
    if (!only) TRY(cu->cuLaunchKernel(s->summarize, 1, 1, 1, 1, 1, 1, 0, stream, reduce, NULL));
    TRY(cu->cuStreamSynchronize(stream));
    TRY(cu->cuMemcpyDtoH(a, s->stats, only ? sizeof(unsigned) : sizeof(a)));
pop:
    cu->cuCtxPopCurrent(&dummy);
    if (ret < 0) goto fail;
    printf("%s %d %u %u %u %u %u %u %u %u\n", av_ts2timestr(f->pts, &in->time_base),
           in->w * in->h, a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7]);
    s->first = 0;
    return ff_filter_frame(ctx->outputs[0], f);
fail:
    av_frame_free(&f);
    return ret;
}

static const AVFilterPad inputs[] = {
    { .name = "default", .type = AVMEDIA_TYPE_VIDEO, .filter_frame = analyze },
};
static const AVFilterPad outputs[] = {
    { .name = "default", .type = AVMEDIA_TYPE_VIDEO, .config_props = configure },
};
const AVFilter ff_vf_ferelix_cuda = {
    .name = "ferelix_cuda",
    .description = NULL_IF_CONFIG_SMALL("Ferelix page statistics"),
    .priv_size = sizeof(Stats),
    .priv_class = &ferelix_cuda_class,
    .uninit = uninit,
    FILTER_INPUTS(inputs),
    FILTER_OUTPUTS(outputs),
    FILTER_SINGLE_PIXFMT(AV_PIX_FMT_CUDA),
    .flags_internal = FF_FILTER_FLAG_HWFRAME_AWARE,
};
