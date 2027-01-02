const test = require("node:test");
const assert = require("node:assert/strict");
const { externalLink } = require("../links.cjs");
test("only web trailer URLs can leave the reader", () => {
  for (const url of ["https://example.com/trailer", "http://example.org/video"])
    assert.equal(externalLink(url), url);
  for (const url of [
    "file:///etc/hosts",
    "ferelix://app/",
    "javascript:alert(1)",
    "https://user:pass@example.org",
    "invalid",
  ])
    assert.equal(externalLink(url), null);
});
