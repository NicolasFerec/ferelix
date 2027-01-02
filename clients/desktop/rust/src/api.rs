use crate::mpv::{Player, Status};
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use std::{
    io::Read,
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};
use url::Url;

pub struct Client {
    agent: ureq::Agent,
    base: String,
    token: String,
    refresh: String,
}
pub struct Card {
    pub title: String,
    pub year: String,
    pub file: Option<u64>,
    pub position: f64,
    pub progress: f32,
    pub poster: Option<eframe::egui::ColorImage>,
}

fn server(address: &str) -> Result<String> {
    let url = Url::parse(address.trim())?;
    ensure!(
        matches!(url.scheme(), "http" | "https")
            && url.has_host()
            && url.username().is_empty()
            && url.password().is_none()
            && url.query().is_none()
            && url.fragment().is_none(),
        "URL"
    );
    Ok(url.as_str().trim_end_matches('/').to_owned())
}
fn field<'a>(v: &'a Value, k: &str) -> Result<&'a str> {
    v[k].as_str()
        .filter(|s| !s.is_empty())
        .context("server response")
}
fn id(v: &Value, k: &str) -> Result<String> {
    let s = field(v, k)?;
    ensure!(
        s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"-_".contains(&c)),
        "ID"
    );
    Ok(s.into())
}
impl Client {
    pub fn login(base: &str, user: &str, password: &str) -> Result<Self> {
        let mut c = Self {
            base: server(base)?,
            agent: ureq::AgentBuilder::new()
                .redirects(0)
                .timeout(Duration::from_secs(8))
                .build(),
            token: String::new(),
            refresh: String::new(),
        };
        let result=c.post("/auth/login",json!({"username":user,"password":password,"device_info":"Ferelix Rust","device_type":"web"}))?;
        c.token = field(&result, "access_token")?.into();
        c.refresh = field(&result, "refresh_token")?.into();
        Ok(c)
    }
    fn req(&self, verb: &str, path: &str) -> ureq::Request {
        let r = self
            .agent
            .request(verb, &format!("{}/api/v1{}", self.base, path));
        if self.token.is_empty() {
            r
        } else {
            r.set("Authorization", &format!("Bearer {}", self.token))
        }
    }
    fn post(&self, path: &str, body: Value) -> Result<Value> {
        Ok(self.req("POST", path).send_json(body)?.into_json()?)
    }
    fn poster(&self, path: &str) -> Option<eframe::egui::ColorImage> {
        let path = path.strip_prefix("/api/v1/items/")?;
        let mut bytes = Vec::new();
        self.req("GET", &format!("/items/{path}"))
            .call()
            .ok()?
            .into_reader()
            .take(4 << 20)
            .read_to_end(&mut bytes)
            .ok()?;
        let mut reader = image::ImageReader::new(std::io::Cursor::new(bytes))
            .with_guessed_format()
            .ok()?;
        let mut limits = image::Limits::default();
        limits.max_image_width = Some(4096);
        limits.max_image_height = Some(4096);
        limits.max_alloc = Some(64 << 20);
        reader.limits(limits);
        let img = reader.decode().ok()?.thumbnail(240, 360).into_rgba8();
        Some(eframe::egui::ColorImage::from_rgba_unmultiplied(
            [img.width() as usize, img.height() as usize],
            &img,
        ))
    }
    pub fn cards(&self, path: &str, q: &str) -> Result<Vec<Card>> {
        let mut req = self.req("GET", path).query("limit", "18");
        if !q.is_empty() {
            req = req.query("q", q);
        }
        let items: Vec<Value> = req.call()?.into_json()?;
        Ok(items
            .iter()
            .take(18)
            .map(|v| Card {
                title: v["title"].as_str().unwrap_or_default().into(),
                year: v["year"]
                    .as_u64()
                    .map(|y| y.to_string())
                    .unwrap_or_default(),
                file: v["playable_file_id"].as_u64(),
                position: if v["resume_active"] == true {
                    v["position_seconds"].as_f64().unwrap_or_default()
                } else {
                    0.
                },
                progress: v["progress_percent"]
                    .as_f64()
                    .unwrap_or_default()
                    .clamp(0., 100.) as f32,
                poster: v["poster_url"].as_str().and_then(|path| self.poster(path)),
            })
            .collect())
    }

    pub fn play(
        &self,
        file: u64,
        start: f64,
        probe: bool,
        passthrough: bool,
        stop: &AtomicBool,
    ) -> Result<()> {
        let created = self.post("/playback-sessions", json!({"media_file_id":file}))?;
        let session = id(&created, "id")?;
        let mut lease = Lease {
            api: self,
            session,
            file,
            position: start,
            stop,
            probe,
            passthrough,
        };
        let token = field(&created, "media_access_token")?;
        for generation in 1..=2 {
            if lease.run(token, generation)? {
                return Ok(());
            }
        }
        bail!("decoder")
    }
}
impl Drop for Client {
    fn drop(&mut self) {
        if !self.refresh.is_empty() {
            let _ = self
                .req("POST", "/auth/logout")
                .send_json(json!({"refresh_token":self.refresh}));
        }
    }
}

struct Lease<'a> {
    api: &'a Client,
    session: String,
    file: u64,
    position: f64,
    stop: &'a AtomicBool,
    probe: bool,
    passthrough: bool,
}
impl Drop for Lease<'_> {
    fn drop(&mut self) {
        let _ = self
            .api
            .req("DELETE", &format!("/playback-sessions/{}", self.session))
            .call();
    }
}

fn profile(codecs: &str) -> Value {
    let video = json!({"Type":"Video","Container":"mp4,mkv,avi,mov,webm,m4v,flv,wmv,ts,m2ts","VideoCodec":codecs,"AudioCodec":codecs});
    let subtitles:Vec<_>="srt subrip ass ssa webvtt vtt pgs hdmv_pgs_subtitle dvd_subtitle vobsub dvb_subtitle mov_text text".split_whitespace().map(|f|json!({"Format":f,"Method":"Embed"})).collect();
    json!({"Name":"Ferelix Rust","Id":"ferelix-rust","DirectPlayProfiles":[video],"HlsProfiles":[video],"SubtitleProfiles":subtitles})
}

impl Lease<'_> {
    fn cancelled(&self) -> bool {
        self.stop.load(Ordering::Relaxed)
    }
    // A failed native decode gets one new generation without copying either stream.
    fn run(&mut self, token: &str, generation: u8) -> Result<bool> {
        let pq = self.probe && std::env::var("FERELIX_TEST_PQ").as_deref() == Ok("1");
        let p = Player::new(self.probe, pq, self.passthrough)?;
        let codecs = p.codecs();
        ensure!(!codecs.is_empty());
        let direct = generation == 1;
        let info=self.api.post(&format!("/start-stream/{}",self.file),json!({
            "DeviceProfile":profile(&codecs),"PlaybackSessionId":self.session,"PlaybackGeneration":generation,
            "EnableDirectPlay":direct,"EnableDirectStream":direct,"AllowVideoStreamCopy":direct,
            "AllowAudioStreamCopy":direct,"StartTimeSeconds":self.position
        }))?;
        let method = match field(&info, "method")? {
            "direct_play" if direct => "DirectPlay",
            "hls_remux" => "DirectStream",
            "hls_transcode" => "Transcode",
            _ => bail!("method"),
        };
        let mut offset = 0.;
        let mut path = format!("/stream/{}", self.file);
        let mut job = None;
        if method != "DirectPlay" {
            let key = id(&info, "job_id")?;
            let deadline = Instant::now() + Duration::from_secs(60);
            loop {
                if self.cancelled() {
                    return Ok(true);
                }
                let state: Value = self
                    .api
                    .req("GET", &format!("/hls/{key}/status"))
                    .call()?
                    .into_json()?;
                if state["playlist_ready"] == true {
                    offset = state["start_time"].as_f64().unwrap_or(self.position);
                    break;
                }
                ensure!(
                    state["status"] != "failed" && Instant::now() < deadline,
                    "HLS"
                );
                std::thread::sleep(Duration::from_millis(300));
            }
            // Only Ferelix-generated HLS needs references to network segments.
            p.send(&["set", "access-references", "yes"])?;
            p.send(&["set", "demuxer-lavf-format", "hls"])?;
            path = format!("/hls/{key}/playlist.m3u8");
            job = Some(key);
        }
        let mut url = Url::parse(&format!("{}/api/v1{path}", self.api.base))?;
        url.query_pairs_mut()
            .append_pair("session_id", &self.session)
            .append_pair("media_token", token);
        let start = (self.position - offset).max(0.);
        if start > 0. {
            p.send(&["set", "start", &start.to_string()])?;
        }
        p.send(&["loadfile", url.as_str()])?;
        let began = Instant::now();
        let mut last = None;
        let mut ready = false;
        let mut duration = None;
        let mut reported = false;
        let mut trimmed = false;
        let mut capture = self.probe && std::env::var_os("FERELIX_CAPTURE").is_some();
        while !self.cancelled() {
            let state = p.wait();
            if matches!(state, Status::Failed) {
                return Ok(false);
            }
            let done = matches!(state, Status::Done | Status::Eof);
            if matches!(state, Status::Restart) {
                if p.get("current-vo").is_empty() {
                    return Ok(false);
                }
                ready = true;
            }
            if !ready {
                if done {
                    return Ok(true);
                }
                if began.elapsed() > Duration::from_secs(20) {
                    return Ok(false);
                }
                continue;
            }
            if !trimmed && began.elapsed() > Duration::from_secs(2) {
                trimmed = true;
                crate::reclaim();
            }
            if self.probe && !reported && began.elapsed() > Duration::from_secs(1) {
                println!("PLAYING {method} {}", codecs.split(',').count());
                reported = true;
                p.send(&["script-message", "osc-show"])?;
            }
            if capture && reported && began.elapsed() > Duration::from_millis(1450) {
                p.send(&["screenshot-to-file", "player.png", "window"])?;
                capture = false;
            }
            if !done && last.is_some_and(|t: Instant| t.elapsed() < Duration::from_secs(3)) {
                continue;
            }
            if let Ok(t) = p.get("time-pos").parse::<f64>() {
                self.position = offset + t.max(0.);
            }
            duration = p
                .get("duration")
                .parse::<f64>()
                .ok()
                .map(|d| d + offset)
                .or(duration);
            if matches!(state, Status::Eof) {
                self.position = duration.unwrap_or(self.position);
            }
            if self.probe && !done {
                let mut stats = json!({});
                for key in [
                    "current-vo",
                    "gpu-context",
                    "mpv-version",
                    "hwdec-current",
                    "video-params/w",
                    "video-params/h",
                    "video-params/gamma",
                    "video-target-params/gamma",
                    "video-target-params/primaries",
                    "video-target-params/pixelformat",
                    "frame-drop-count",
                    "decoder-frame-drop-count",
                    "time-pos",
                ] {
                    stats[key] = json!(p.get(key));
                }
                println!("STATS {stats}");
            }
            let response=self.api.post(&format!("/playback-sessions/{}/heartbeat",self.session),json!({
                "position_seconds":self.position,"duration_seconds":duration,"playback_generation":generation,
                "play_method":method,"transcoding_job_id":job,"is_paused":p.get("pause")=="yes","is_buffering":p.get("paused-for-cache")=="yes"
            }))?;
            if done || response["kicked"] == true {
                return Ok(true);
            }
            last = Some(Instant::now());
        }
        Ok(true)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn no_credentials_in_server_url() {
        for value in [
            "file:///tmp/x",
            "https://user:pass@example.com",
            "https://example.com/?token=A",
        ] {
            assert!(server(value).is_err());
        }
        assert_eq!(
            server("https://example.com/ferelix/").unwrap(),
            "https://example.com/ferelix"
        );
    }
    #[test]
    fn scoped_job_paths() {
        assert!(id(&json!({"id":"../login"}), "id").is_err());
    }
    #[test]
    fn capabilities() {
        let p = profile("hevc,dts");
        assert_eq!(p["DirectPlayProfiles"][0]["VideoCodec"], "hevc,dts");
        assert!(
            p["SubtitleProfiles"]
                .as_array()
                .unwrap()
                .iter()
                .any(|v| v["Format"] == "hdmv_pgs_subtitle")
        );
    }
}
