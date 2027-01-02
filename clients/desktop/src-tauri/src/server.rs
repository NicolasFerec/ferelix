use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::{
    fs,
    net::UdpSocket,
    path::{Path, PathBuf},
    sync::RwLock,
    time::{Duration, Instant},
};
use tauri::{
    Url,
    http::{Request, Response},
};

pub struct Server {
    pub client: reqwest::Client,
    pub base: RwLock<String>,
    pub file: PathBuf,
    pub ui: PathBuf,
}

fn validated(value: &str) -> Result<String> {
    let u = Url::parse(value)?;
    ensure!(
        matches!(u.scheme(), "http" | "https")
            && u.has_host()
            && u.username().is_empty()
            && u.password().is_none()
            && u.query().is_none()
            && u.fragment().is_none(),
        "invalid server"
    );
    Ok(u.as_str().trim_end_matches('/').to_owned())
}
pub fn external(u: &Url) -> bool {
    matches!(u.scheme(), "https" | "http")
        && u.has_host()
        && u.username().is_empty()
        && u.password().is_none()
        && u.host_str() != Some("tauri.localhost")
}
pub fn local(u: &Url) -> bool {
    let origin = if cfg!(windows) {
        ("http", "tauri.localhost")
    } else {
        ("tauri", "localhost")
    };
    (u.scheme(), u.host_str()) == (origin.0, Some(origin.1))
        && u.port().is_none()
        && !u.path().starts_with("/api/")
}

impl Server {
    pub fn new(file: PathBuf, ui: PathBuf) -> Result<Self> {
        let client = reqwest::Client::builder()
            .connect_timeout(Duration::from_secs(8))
            .redirect(reqwest::redirect::Policy::none())
            .build()?;
        let base = fs::read_to_string(&file)
            .ok()
            .and_then(|v| validated(&v).ok())
            .unwrap_or_default();
        Ok(Self {
            client,
            base: RwLock::new(base),
            file,
            ui,
        })
    }
    pub fn current(&self) -> String {
        self.base.read().unwrap().clone()
    }
    pub async fn change(&self, value: &str) -> Result<()> {
        let mut next = String::new();
        if !value.is_empty() {
            next = validated(value)?;
            let res = self
                .client
                .get(format!("{next}/api/v1/setup/status"))
                .timeout(Duration::from_secs(6))
                .send()
                .await?;
            ensure!(
                res.status().is_success() && res.json::<Value>().await?["setup_complete"] == true,
                "server unavailable"
            );
        }
        let mut current = self.base.write().unwrap();
        ensure!(
            next.is_empty() || current.is_empty() || next == *current,
            "disconnect first"
        );
        fs::write(&self.file, &next)?;
        *current = next;
        Ok(())
    }
    pub fn stream(&self, path: &str) -> Result<String> {
        let base = self.current();
        let (file, query) = path
            .strip_prefix("/api/v1/stream/")
            .and_then(|s| s.split_once('?'))
            .context("not a stream")?;
        ensure!(
            !base.is_empty() && !file.is_empty() && file.bytes().all(|b| b.is_ascii_digit()),
            "invalid file"
        );
        let u = Url::parse(&format!("{base}/api/v1/stream/{file}?{query}"))?;
        for key in ["session_id", "media_token"] {
            ensure!(
                u.query_pairs().any(|(k, v)| k == key && !v.is_empty()),
                "missing grant"
            );
        }
        Ok(u.into())
    }
    pub async fn serve(&self, req: Request<Vec<u8>>) -> Result<Response<Vec<u8>>> {
        let path = req.uri().path();
        if !path.starts_with("/api/") {
            return asset(&self.ui, path);
        }
        let base = self.current();
        ensure!(!base.is_empty(), "no server");
        let target = Url::parse(&format!(
            "{base}{}",
            req.uri().path_and_query().context("missing path")?
        ))?;
        ensure!(
            target.as_str().starts_with(&format!("{base}/api/")),
            "invalid destination"
        );
        let (parts, body) = req.into_parts();
        let mut headers = parts.headers;
        for key in [
            "host",
            "origin",
            "referer",
            "cookie",
            "content-length",
            "accept-encoding",
            "connection",
            "proxy-authorization",
        ] {
            headers.remove(key);
        }
        let mut res = self
            .client
            .request(parts.method, target)
            .headers(headers)
            .body(body)
            .timeout(Duration::from_secs(120))
            .send()
            .await?;
        ensure!(
            !res.status().is_redirection() || res.status() == 304,
            "redirect"
        );
        let mut out = Response::builder()
            .status(res.status())
            .header("content-security-policy", "default-src 'none'; sandbox");
        for key in [
            "content-type",
            "content-range",
            "accept-ranges",
            "cache-control",
            "etag",
            "last-modified",
            "retry-after",
            "content-disposition",
        ] {
            if let Some(value) = res.headers().get(key) {
                out = out.header(key, value);
            }
        }
        // DirectPlay goes from libmpv to the server. Only API responses, artwork
        // and individual HLS segments pass through the WebView protocol.
        let mut data = Vec::new();
        while let Some(chunk) = res.chunk().await? {
            ensure!(
                data.len() + chunk.len() <= 128 * 1024 * 1024,
                "response too large"
            );
            data.extend_from_slice(&chunk);
        }
        Ok(out.body(data)?)
    }
}
fn asset(ui: &Path, path: &str) -> Result<Response<Vec<u8>>> {
    ensure!(
        !path.contains(['\\', ':']) && !path.split('/').any(|s| s == ".."),
        "asset path"
    );
    let file = ui.join(path.trim_start_matches('/'));
    let file = if file.is_file() {
        file
    } else {
        ui.join("index.html")
    };
    ensure!(
        file.canonicalize()?.starts_with(ui.canonicalize()?),
        "invalid asset"
    );
    Ok(Response::builder()
        .header(
            "Content-Type",
            mime_guess::from_path(&file)
                .first_or_octet_stream()
                .as_ref(),
        )
        .header("Cache-Control", "no-cache")
        .body(fs::read(file)?)?)
}

pub fn scan(broadcast: Vec<u8>, dns: Vec<u8>) -> Result<Vec<Value>> {
    ensure!(
        broadcast.len() == 42 && broadcast.starts_with(b"FERELIX/1 ") && dns.len() <= 512,
        "invalid discovery"
    );
    let socket = UdpSocket::bind("0.0.0.0:0")?;
    socket.set_broadcast(true)?;
    let _ = socket.send_to(&broadcast, "255.255.255.255:45821");
    let _ = socket.send_to(&dns, "224.0.0.251:5353");
    let end = Instant::now() + Duration::from_millis(1800);
    let mut buffer = [0; 8193];
    let mut replies = vec![];
    while replies.len() < 128 {
        let Some(left) = end.checked_duration_since(Instant::now()) else {
            break;
        };
        socket.set_read_timeout(Some(left))?;
        let Ok((n, addr)) = socket.recv_from(&mut buffer) else {
            break;
        };
        if n < buffer.len() {
            replies.push(json!({"address":addr.ip().to_string(),"bytes":&buffer[..n]}));
        }
    }
    Ok(replies)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn boundaries() {
        for value in [
            "file:///tmp/x",
            "https://u:p@local/",
            "https://host/?token=x",
        ] {
            assert!(validated(value).is_err());
        }
        assert_eq!(
            local(&Url::parse("http://tauri.localhost/").unwrap()),
            cfg!(windows)
        );
        assert_eq!(
            local(&Url::parse("tauri://localhost/").unwrap()),
            !cfg!(windows)
        );
        assert!(!local(
            &Url::parse("http://tauri.localhost/api/v1/items").unwrap()
        ));
        assert!(external(
            &Url::parse("https://example.org/trailer").unwrap()
        ));
        assert!(!external(&Url::parse("javascript:alert(1)").unwrap()));
        let server = Server::new(PathBuf::new(), PathBuf::new()).unwrap();
        *server.base.write().unwrap() = "https://host/base".into();
        for path in [
            "//evil",
            "/api/v1/stream/1",
            "/api/v1/stream/../1?session_id=s&media_token=m",
        ] {
            assert!(server.stream(path).is_err());
        }
        let path = "/api/v1/stream/1?session_id=s&media_token=m";
        assert_eq!(
            server.stream(path).unwrap(),
            format!("https://host/base{path}")
        );
    }
}
