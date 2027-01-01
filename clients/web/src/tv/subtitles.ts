export function parseVtt(text: string) {
    const seconds = (s: string) => s.split(":").reduce((n, v) => 60 * n + Number(v), 0);
    return text
        .replace(/\r/g, "")
        .split(/\n\n+/)
        .flatMap((block) => {
            const match = block.match(/^([\d:.]+) --> ([\d:.]+).*\n([\s\S]+)/m);
            return match
                ? [
                      {
                          start: seconds(match[1]),
                          end: seconds(match[2]),
                          text: match[3]
                              .replace(/<[^>]+>/g, "")
                              .replace(/&amp;/g, "&")
                              .replace(/&lt;/g, "<")
                              .replace(/&gt;/g, ">")
                              .trim(),
                      },
                  ]
                : [];
        });
}
