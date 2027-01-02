function externalLink(value) {
  if (!URL.canParse(value)) return null;
  const url = new URL(value);
  if (
    !["https:", "http:"].includes(url.protocol) ||
    url.username ||
    url.password
  )
    return null;
  return url.href;
}
module.exports = { externalLink };
