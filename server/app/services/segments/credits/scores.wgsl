// A workgroup evaluates one observation. Each lane handles one neuron.
// Head 0 uses both the frame and context, head 1 only the frame.
const N: u32 = FEATURE_COUNTu;
@group(0) @binding(0) var<storage, read> params: array<f32>;
@group(0) @binding(1) var<storage, read> inputs: array<f32>;
@group(0) @binding(2) var<storage, read_write> scores: array<f32>;
var<workgroup> partial: array<f32,32>;

@compute @workgroup_size(32)
fn score(@builtin(workgroup_id) group: vec3<u32>, @builtin(local_invocation_index) lane: u32) {
    let head = lane / 16u;
    let unit = lane % 16u;
    let size = (2u - head) * N;
    // mean, scale, 16 input weight rows, 16 biases, 16 outputs, offset
    let base = head * (36u * N + 33u);
    let bias = base + 18u * size;
    var accum = params[bias + unit];
    for (var j = 0u; j < size; j++) {
        let v = inputs[group.x * 2u * N + j];
        let x = clamp((v - params[base+j]) / params[base+size+j], -5.0, 5.0);
        accum += x * params[base+(unit+2u)*size+j];
    }
    partial[lane] = tanh(accum) * params[bias+16u+unit];
    workgroupBarrier();
    if (unit == 0u) {
        var logit = params[bias+32u];
        for (var i = 0u; i < 16u; i++) {
            logit += partial[lane+i];
        }
        scores[group.x*2u+head] = 1.0 / (1.0 + exp(-clamp(logit,-60.0,60.0)));
    }
}
