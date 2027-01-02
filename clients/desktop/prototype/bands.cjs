// Fixed IDs let mpv keep the unchanged parts of the OSD, including transparent
// rows. Send cleared bands too, so hiding a menu never leaves stale pixels.
function changedBands(bitmap, previous, width, height) {
  const stride = width * 4;
  if (bitmap.length !== stride * height) throw Error("Unexpected bitmap size");
  const bands = [];
  for (let id = 0; id < 8; id++) {
    const top = Math.floor((id * height) / 8);
    const bottom = Math.floor(((id + 1) * height) / 8);
    const offset = top * stride,
      end = bottom * stride;
    if (
      bottom > top &&
      !bitmap.subarray(offset, end).equals(previous.subarray(offset, end))
    )
      bands.push({ id, top, bottom, offset, length: end - offset });
  }
  return bands;
}
module.exports = { changedBands };
