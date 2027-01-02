// Only the release tooling signs manifests. The Windows host verifies the
// signature before using any filenames, then verifies each block and the EXE.
use anyhow::{Context, Result, ensure};
use ring::signature::{RSA_PKCS1_2048_8192_SHA256, UnparsedPublicKey};
use semver::Version;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    fs,
    path::{Path, PathBuf},
    time::Duration,
};

#[derive(Deserialize)]
struct Manifest {
    name: String,
    sha256: String,
    parts: Vec<String>,
    #[serde(default)]
    sources: HashMap<String, String>,
}
#[derive(Deserialize)]
struct Release {
    draft: bool,
    prerelease: bool,
    tag_name: String,
}
fn hash(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}
fn blocks(data: &[u8]) -> HashMap<String, &[u8]> {
    let mut parts = HashMap::new();
    let mut start = 0;
    for name in ["decoder", "host", "ui"] {
        let marker = format!("FerelixDesktop-v1-{name}-4d52c11a");
        let Some(offset) = memchr::memmem::find(&data[start..], marker.as_bytes()) else {
            return HashMap::new();
        };
        let part = &data[start..start + offset];
        parts.insert(hash(part), part);
        start += offset;
    }
    parts.insert(hash(&data[start..]), &data[start..]);
    parts
}
fn verify(
    key: &[u8],
    data: &[u8],
    signature: &[u8],
    version: &Version,
    arch: &str,
) -> Result<Manifest> {
    UnparsedPublicKey::new(&RSA_PKCS1_2048_8192_SHA256, key)
        .verify(data, signature)
        .map_err(|_| anyhow::anyhow!("untrusted update"))?;
    let manifest: Manifest = serde_json::from_slice(data)?;
    ensure!(
        manifest.name == format!("Ferelix-Desktop-{version}-{arch}.exe")
            && manifest.parts.len() == 4,
        "wrong target"
    );
    for digest in &manifest.parts {
        ensure!(
            digest.len() == 64 && digest.bytes().all(|b| b.is_ascii_hexdigit()),
            "invalid digest"
        );
    }
    Ok(manifest)
}
async fn read(client: &reqwest::Client, version: &Version, name: &str) -> Result<Option<Vec<u8>>> {
    let url = format!(
        "https://github.com/NicolasFerec/ferelix/releases/download/desktop/v{version}/{name}"
    );
    let res = client.get(url).send().await?;
    if matches!(res.status().as_u16(), 404 | 410) {
        return Ok(None);
    }
    Ok(Some(res.error_for_status()?.bytes().await?.to_vec()))
}

pub struct Pending(pub PathBuf, pub String);
impl Pending {
    pub fn install(self) -> Result<()> {
        ensure!(hash(&fs::read(&self.0)?) == self.1, "installer changed");
        std::process::Command::new(self.0)
            .args(["/VERYSILENT", "/NORESTART"])
            .spawn()?;
        Ok(())
    }
}
pub async fn check(root: &Path, profile: &Path) -> Result<Option<Pending>> {
    let current = Version::parse(fs::read_to_string(root.join("version.txt"))?.trim())?;
    let preview = !current.pre.is_empty() || profile.join("preview").exists();
    let client = reqwest::Client::builder()
        .user_agent("Ferelix Desktop")
        .timeout(Duration::from_secs(180))
        .build()?;
    let releases: Vec<Release> = client
        .get("https://api.github.com/repos/NicolasFerec/ferelix/releases?per_page=100")
        .timeout(Duration::from_secs(15))
        .send()
        .await?
        .error_for_status()?
        .json()
        .await?;
    let Some(version) = releases
        .into_iter()
        .filter(|r| !r.draft && (preview || !r.prerelease))
        .filter_map(|r| Version::parse(r.tag_name.strip_prefix("desktop/v")?).ok())
        .filter(|v| v > &current && (preview || v.pre.is_empty()))
        .max()
    else {
        return Ok(None);
    };
    let arch = if cfg!(target_arch = "aarch64") {
        "arm64"
    } else {
        "x64"
    };
    let name = format!("desktop-{arch}.json");
    let data = read(&client, &version, &name).await?.context("manifest")?;
    let signature = read(&client, &version, &format!("{name}.sig"))
        .await?
        .context("signature")?;
    let m = verify(
        &fs::read(root.join("updates.der"))?,
        &data,
        &signature,
        &version,
        arch,
    )?;
    let base = fs::read(root.join("base.bin")).unwrap_or_default();
    let cached = blocks(&base);
    let mut output = Vec::new();
    for digest in &m.parts {
        if let Some(part) = cached.get(digest) {
            output.extend_from_slice(part);
            continue;
        }
        let source = m
            .sources
            .get(digest)
            .map(|s| Version::parse(s))
            .transpose()?
            .unwrap_or_else(|| version.clone());
        let Some(part) = read(&client, &source, &format!("{digest}.bin")).await? else {
            output = read(&client, &version, &m.name)
                .await?
                .context("installer")?;
            break;
        };
        ensure!(hash(&part) == *digest, "corrupt block");
        output.extend_from_slice(&part);
    }
    ensure!(hash(&output) == m.sha256, "invalid installer");
    let dest = profile.join(m.name);
    fs::write(&dest, output)?;
    if preview {
        fs::write(profile.join("preview"), "1")?;
    }
    Ok(Some(Pending(dest, m.sha256)))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn block_reuse() {
        let mut old = b"setup".to_vec();
        for name in ["decoder", "host", "ui"] {
            old.extend_from_slice(format!("FerelixDesktop-v1-{name}-4d52c11a-v1").as_bytes());
        }
        let cached = blocks(&old);
        assert_eq!(cached.len(), 4);
        let mut new = old.clone();
        new.push(3);
        assert_eq!(
            blocks(&new)
                .keys()
                .filter(|key| cached.contains_key(*key))
                .count(),
            3
        );
        assert!(blocks(b"invalid").is_empty());
        assert!(verify(b"bad", b"{}", b"wrong", &Version::new(1, 0, 0), "x64").is_err());
    }
    #[test]
    fn signed_installers() {
        let Ok(dir) = std::env::var("FERELIX_INSTALLERS") else {
            return;
        };
        let root = PathBuf::from(dir);
        let arch = if cfg!(target_arch = "aarch64") {
            "arm64"
        } else {
            "x64"
        };
        let name = format!("desktop-{arch}.json");
        let data = fs::read(root.join(&name)).unwrap();
        let sig = fs::read(root.join(format!("{name}.sig"))).unwrap();
        let key = fs::read(root.join("updates.der")).unwrap();
        let version = Version::parse("0.1.0-alpha.2").unwrap();
        let manifest = verify(&key, &data, &sig, &version, arch).unwrap();
        assert!(verify(&key, &data, &sig, &version, "wrong").is_err());
        let old = fs::read(root.join(format!("Ferelix-Desktop-0.1.0-alpha.1-{arch}.exe"))).unwrap();
        let base = blocks(&old);
        assert_eq!(base.len(), 4);
        let mut output = Vec::new();
        for (i, digest) in manifest.parts.iter().enumerate() {
            if i == 1 || i == 2 {
                output.extend_from_slice(base[digest]);
            } else {
                output.extend(fs::read(root.join(format!("{digest}.bin"))).unwrap());
            }
        }
        assert_eq!(hash(&output), manifest.sha256);
    }
}
