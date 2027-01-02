const path = require("node:path");

function loadDecoder(resources, arch, supportsAVX2, load) {
  if (arch === "x64" && supportsAVX2()) {
    try {
      return load(path.join(resources, "libmpv-v3.dll"));
    } catch {
      // A missing or unloadable optimized build must not disable playback.
    }
  }
  return load(path.join(resources, "libmpv-2.dll"));
}

function windowsDecoder(ffi, resources) {
  return loadDecoder(
    resources,
    process.arch,
    () => {
      const kernel = ffi.load("kernel32.dll");
      // PF_AVX2_INSTRUCTIONS_AVAILABLE accounts for OS support as well.
      return kernel.func("int IsProcessorFeaturePresent(uint32_t)")(40);
    },
    (file) => ffi.load(file),
  );
}
module.exports = { loadDecoder, windowsDecoder };
