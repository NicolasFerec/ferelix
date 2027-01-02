// Only the release tooling signs manifests. The Windows host verifies the
// signature before using any filenames, then verifies each block and the EXE.
use anyhow::{Context, Result, ensure};
use ring::signature::{RSA_PKCS1_2048_8192_SHA256, UnparsedPublicKey};
use semver::Version;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    fs::{self, File},
    io::{self, Read, Seek, SeekFrom, Write},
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
fn hash(mut input: impl Read) -> Result<String> {
    let mut sha = Sha256::new();
    io::copy(&mut input, &mut sha)?;
    Ok(format!("{:x}", sha.finalize()))
}

// Keep offsets instead of holding both installers in memory. Overlap reads so
// a marker split across two buffers is still recognized.
fn blocks(input: &mut (impl Read + Seek)) -> Result<HashMap<String, (u64, u64)>> {
    let mut parts = HashMap::new();
    let mut start = 0;
    let mut buf = vec![0; 65536];
    for name in ["decoder", "host", "ui"] {
        let marker = format!("FerelixDesktop-v1-{name}-4d52c11a");
        let mut pos = start;
        let end = loop {
            input.seek(SeekFrom::Start(pos))?;
            let n = input.read(&mut buf)?;
            if n < marker.len() {
                return Ok(HashMap::new());
            }
            if let Some(i) = memchr::memmem::find(&buf[..n], marker.as_bytes()) {
                break pos + i as u64;
            }
            pos += (n - marker.len() + 1) as u64;
        };
        input.seek(SeekFrom::Start(start))?;
        parts.insert(hash(input.take(end - start))?, (start, end - start));
        start = end;
    }
    let end = input.seek(SeekFrom::End(0))?;
    input.seek(SeekFrom::Start(start))?;
    parts.insert(hash(input)?, (start, end - start));
    Ok(parts)
}
fn copy_block(
    input: &mut (impl Read + Seek),
    (offset, len): (u64, u64),
    mut output: impl Write,
) -> Result<()> {
    input.seek(SeekFrom::Start(offset))?;
    ensure!(
        io::copy(&mut input.take(len), &mut output)? == len,
        "short block"
    );
    Ok(())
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
async fn fetch(
    client: &reqwest::Client,
    version: &Version,
    name: &str,
) -> Result<Option<reqwest::Response>> {
    let url = format!(
        "https://github.com/NicolasFerec/ferelix/releases/download/desktop/v{version}/{name}"
    );
    let res = client.get(url).send().await?;
    if matches!(res.status().as_u16(), 404 | 410) {
        return Ok(None);
    }
    Ok(Some(res.error_for_status()?))
}
async fn download(
    mut response: reqwest::Response,
    output: &mut File,
    expected: &str,
) -> Result<()> {
    let mut sha = Sha256::new();
    while let Some(chunk) = response.chunk().await? {
        sha.update(&chunk);
        output.write_all(&chunk)?;
    }
    ensure!(
        format!("{:x}", sha.finalize()) == expected,
        "corrupt download"
    );
    Ok(())
}

pub struct Pending(pub PathBuf, pub String);
impl Pending {
    pub fn install(self) -> Result<()> {
        ensure!(hash(File::open(&self.0)?)? == self.1, "installer changed");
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
    let data = fetch(&client, &version, &name)
        .await?
        .context("manifest")?
        .bytes()
        .await?;
    let signature = fetch(&client, &version, &format!("{name}.sig"))
        .await?
        .context("signature")?
        .bytes()
        .await?;
    let m = verify(
        &fs::read(root.join("updates.der"))?,
        &data,
        &signature,
        &version,
        arch,
    )?;
    let mut base = File::open(root.join("base.bin")).ok();
    let cached = base
        .as_mut()
        .and_then(|f| blocks(f).ok())
        .unwrap_or_default();
    let dest = profile.join(&m.name);
    let temp = dest.with_extension("part");
    let mut output = File::create(&temp)?;
    for digest in &m.parts {
        if let (Some(file), Some(&range)) = (base.as_mut(), cached.get(digest)) {
            copy_block(file, range, &mut output)?;
            continue;
        }
        let source = m
            .sources
            .get(digest)
            .map(|s| Version::parse(s))
            .transpose()?
            .unwrap_or_else(|| version.clone());
        let Some(part) = fetch(&client, &source, &format!("{digest}.bin")).await? else {
            output.rewind()?;
            output.set_len(0)?;
            download(
                fetch(&client, &version, &m.name)
                    .await?
                    .context("installer")?,
                &mut output,
                &m.sha256,
            )
            .await?;
            break;
        };
        download(part, &mut output, digest).await?;
    }
    drop(output);
    ensure!(hash(File::open(&temp)?)? == m.sha256, "invalid installer");
    fs::rename(temp, &dest)?;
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
        let mut old = vec![0; 65530];
        for name in ["decoder", "host", "ui"] {
            old.extend_from_slice(format!("FerelixDesktop-v1-{name}-4d52c11a-v1").as_bytes());
        }
        let cached = blocks(&mut io::Cursor::new(&old)).unwrap();
        assert_eq!(cached.len(), 4);
        let mut new = old.clone();
        new.push(3);
        assert_eq!(
            blocks(&mut io::Cursor::new(&new))
                .unwrap()
                .keys()
                .filter(|key| cached.contains_key(*key))
                .count(),
            3
        );
        assert!(blocks(&mut io::Cursor::new(b"invalid")).unwrap().is_empty());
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
        let mut old =
            File::open(root.join(format!("Ferelix-Desktop-0.1.0-alpha.1-{arch}.exe"))).unwrap();
        let base = blocks(&mut old).unwrap();
        assert_eq!(base.len(), 4);
        let mut output = Vec::new();
        for (i, digest) in manifest.parts.iter().enumerate() {
            if i == 1 || i == 2 {
                copy_block(&mut old, base[digest], &mut output).unwrap();
            } else {
                output.extend(fs::read(root.join(format!("{digest}.bin"))).unwrap());
            }
        }
        assert_eq!(hash(output.as_slice()).unwrap(), manifest.sha256);
    }
}
