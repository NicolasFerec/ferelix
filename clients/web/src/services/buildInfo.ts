export function buildInfo(revision: string, ref = "", repository = "NicolasFerec/ferelix-server") {
    if (!/^[a-f0-9]{40}$/.test(revision) || !/^[\w.-]+\/[\w.-]+$/.test(repository)) return null;
    const tag = ref.startsWith("refs/tags/v") ? ref.slice("refs/tags/".length) : "";
    const channel = tag
        ? tag.split("+")[0].includes("-")
            ? "preview"
            : "stable"
        : ref === "refs/heads/main"
          ? "rolling"
          : "dev";
    const label = tag || revision.slice(0, 7);
    const repositoryUrl = `https://github.com/${repository}`;
    return {
        channel,
        label,
        revision,
        repositoryUrl,
        name: repository.replace("/", " / "),
        url: `${repositoryUrl}/commit/${revision}`,
    };
}
